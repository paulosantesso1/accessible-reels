"""Single-video downloads, independent of the embedded player."""
import json
import os
import re
import hashlib
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from app_logging import get_logger, sanitize
from audio_extract import AudioExtractError, extract_m4a
from instagram.search import validate_reel_url
from tiktok.search import validate_search_result_url
from tiktok.video_controls import VideoControlError
from youtube.search import validate_youtube_url


class VideoDownloadError(Exception):
    pass


def bundled_ytdlp_path(exe_name: str) -> Path:
    """Locate yt-dlp in both legacy and PyInstaller 6 onedir layouts."""
    roots = [Path(sys.executable).resolve().parent]
    bundle_root = getattr(sys, '_MEIPASS', None)
    if bundle_root:
        roots.append(Path(bundle_root))
    for root in roots:
        candidate = root / exe_name
        if candidate.is_file():
            return candidate
    return roots[0] / exe_name


YTDLP_EXE_NAME = 'yt-dlp.exe' if os.name == 'nt' else 'yt-dlp'


def ytdlp_path() -> Path:
    """The engine the app runs: the bundled copy when installed, the repository copy otherwise."""
    if getattr(sys, 'frozen', False):
        return bundled_ytdlp_path(YTDLP_EXE_NAME)
    return Path(__file__).resolve().parent / YTDLP_EXE_NAME


# yt-dlp releases often, so the installed app refreshes it by itself, at most once a day.
YTDLP_UPDATE_INTERVAL = 24 * 60 * 60
# A stuck update must never hold a download for long.
YTDLP_UPDATE_TIMEOUT = 60
DOWNLOAD_WAIT_FOR_UPDATE = 5
# After a failed download, look for a new engine at most this often (a list may fail many times).
FAILURE_UPDATE_INTERVAL = 15 * 60

# Held while yt-dlp replaces its own executable; a download waits for it only briefly.
_engine_update_lock = threading.Lock()
_downloads_guard = threading.Lock()
_active_downloads = 0
_last_failure_update = None


@contextmanager
def _engine_in_use():
    global _active_downloads
    # Count first, so a background update that starts now sees the download and steps aside.
    with _downloads_guard:
        _active_downloads += 1
    try:
        if _engine_update_lock.acquire(timeout=DOWNLOAD_WAIT_FOR_UPDATE):
            _engine_update_lock.release()
        else:
            get_logger().warning('Download engine update still running; downloading with the current engine')
        yield
    finally:
        with _downloads_guard:
            _active_downloads -= 1


def _engine_was_updated(output):
    return 'updated yt-dlp' in (output or '').lower()


MEDIA_SUFFIXES = {'.mp4', '.m4v', '.webm', '.mkv', '.m4a', '.opus', '.mp3', '.ogg'}
# Audio-only streams first (YouTube); TikTok and Instagram only offer video with sound, whose
# audio track is then copied out by audio_extract.
AUDIO_FORMAT = 'bestaudio[ext=m4a]/bestaudio/best[ext=mp4]/best'


def settings_path(local_app_data=None):
    root = Path(local_app_data or os.environ.get('LOCALAPPDATA') or Path.home())
    return root / 'Accessible Reels' / 'download-settings.json'


def load_download_settings(*, local_app_data=None, path=None):
    target = Path(path) if path is not None else settings_path(local_app_data)
    try:
        value = json.loads(target.read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


_settings_lock = threading.Lock()


def save_download_settings(values, *, local_app_data=None, path=None):
    target = Path(path) if path is not None else settings_path(local_app_data)
    # The engine update saves from a background thread; without the lock, a save made in the
    # interface at the same moment could be lost or collide on the temporary file.
    with _settings_lock:
        target.parent.mkdir(parents=True, exist_ok=True)
        settings = load_download_settings(local_app_data=local_app_data, path=target)
        settings.update(values)
        temporary = target.with_suffix('.tmp')
        temporary.write_text(json.dumps(settings, ensure_ascii=False), encoding='utf-8')
        temporary.replace(target)
        return settings


def load_download_folder(*, local_app_data=None):
    folder = load_download_settings(local_app_data=local_app_data).get('folder')
    return Path(folder) if isinstance(folder, str) and folder and Path(folder).is_absolute() else None


def save_download_folder(folder, *, local_app_data=None):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    save_download_settings({'folder': str(folder)}, local_app_data=local_app_data)
    return folder


def _run_engine_update(exe_path):
    import subprocess

    creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    try:
        process = subprocess.run(
            [str(exe_path), '-U'], capture_output=True, text=True,
            creationflags=creationflags, timeout=YTDLP_UPDATE_TIMEOUT,
        )
    except subprocess.TimeoutExpired as error:
        raise VideoDownloadError('O atualizador do motor de download demorou demais para responder.') from error
    except OSError as error:
        raise VideoDownloadError('Não foi possível executar o atualizador do motor de download.') from error
    output = '\n'.join(part.strip() for part in (process.stdout or '', process.stderr or '') if part.strip())
    if process.returncode != 0:
        detail = sanitize(output or 'Falha desconhecida.')[:500]
        raise VideoDownloadError(detail)
    return output


def update_ytdlp(exe_path):
    """Update the engine now (asked by the user); waits for any other update to finish."""
    if not _engine_update_lock.acquire(timeout=YTDLP_UPDATE_TIMEOUT):
        raise VideoDownloadError('Outra atualização do motor de download ainda está em andamento.')
    try:
        return _run_engine_update(exe_path)
    finally:
        _engine_update_lock.release()


def auto_update_ytdlp(*, local_app_data=None, clock=time.time):
    """Refresh the engine in the background, without asking and without speaking.

    Only in the installed app (from source it would rewrite the tracked yt-dlp.exe), only
    with the setting on, and at most once a day. Returns the started thread, or None.
    """
    if not getattr(sys, 'frozen', False):
        return None
    settings = load_download_settings(local_app_data=local_app_data)
    if not settings.get('check_ytdlp_updates', True):
        return None
    last = settings.get('ytdlp_last_update_check')
    # A clock moved backwards counts as due, so the check is never postponed forever.
    if isinstance(last, (int, float)) and 0 <= clock() - last < YTDLP_UPDATE_INTERVAL:
        return None
    thread = threading.Thread(target=_background_engine_update, args=(local_app_data, clock), daemon=True)
    thread.start()
    return thread


def _background_engine_update(local_app_data, clock):
    exe_path = ytdlp_path()
    if not exe_path.is_file() or not _engine_update_lock.acquire(blocking=False):
        return
    try:
        with _downloads_guard:
            busy = _active_downloads > 0
        if busy:
            get_logger().info('Download engine update postponed: a download is running')
            return
        try:
            output = _run_engine_update(exe_path)
        except VideoDownloadError as error:
            # Silent by design: the current engine stays in place and the next opening retries.
            get_logger().warning('Download engine update failed: %s', sanitize(str(error))[:200])
            return
        save_download_settings({'ytdlp_last_update_check': clock()}, local_app_data=local_app_data)
        get_logger().info('Download engine update checked: updated=%s', _engine_was_updated(output))
    finally:
        _engine_update_lock.release()


def _refresh_engine_after_failure(notice, *, local_app_data=None, clock=time.time):
    """After yt-dlp failed, look for a newer engine and tell the user.

    Returns (installed, note): whether a newer engine is in place, and what to add to the error otherwise.
    """
    global _last_failure_update
    if not getattr(sys, 'frozen', False):
        return False, ''
    if not load_download_settings(local_app_data=local_app_data).get('check_ytdlp_updates', True):
        return False, ''
    exe_path = ytdlp_path()
    if not exe_path.is_file():
        return False, ''
    now = clock()
    if _last_failure_update is not None and 0 <= now - _last_failure_update < FAILURE_UPDATE_INTERVAL:
        return False, ''
    _last_failure_update = now
    notice('O download falhou. Verificando se há atualização do motor de download...')
    try:
        output = update_ytdlp(exe_path)
    except VideoDownloadError as error:
        get_logger().warning('Download engine update after failure failed: %s', sanitize(str(error))[:200])
        return False, ' Não foi possível atualizar o motor de download.'
    save_download_settings({'ytdlp_last_update_check': now}, local_app_data=local_app_data)
    if not _engine_was_updated(output):
        return False, ' O motor de download já está na versão mais recente.'
    notice('Motor de download atualizado. Tentando baixar novamente...')
    return True, ''


def video_url(value, platform):
    if platform == 'TikTok':
        return validate_search_result_url(value)
    if platform == 'Instagram':
        return validate_reel_url(value)
    if platform == 'YouTube':
        return validate_youtube_url(value)
    raise VideoDownloadError('Plataforma não suportada.')


def media_url(value, platform):
    hosts = {'TikTok': ('tiktokcdn.com', 'tiktokcdn-us.com', 'tiktokcdn-eu.com', 'byteoversea.com', 'ibytedtos.com', 'muscdn.com'),
             'Instagram': ('cdninstagram.com', 'fbcdn.net'),
             'YouTube': ('googlevideo.com',)}.get(platform, ())
    try:
        parsed = urlsplit(value or '')
        tiktok_play = (platform == 'TikTok' and parsed.hostname in ('www.tiktok.com', 'tiktok.com')
                       and parsed.path.rstrip('/') == '/aweme/v1/play')
        tiktok_media = (platform == 'TikTok' and (parsed.hostname or '').endswith('.tiktok.com')
                        and parsed.path.startswith('/video/tos/'))
        if (parsed.scheme == 'https' and not parsed.username and not parsed.password
                and parsed.port in (None, 443)
                and (tiktok_play or tiktok_media or any(parsed.hostname == host or (parsed.hostname or '').endswith('.' + host) for host in hosts))):
            return value
    except ValueError:
        pass
    return None


def download_error(error, audio=False):
    message = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', str(error))
    if 'Unexpected response from webpage request' in message:
        return ('O TikTok não forneceu os dados do vídeo ao downloader. '
                'Não foi possível baixar também pelo endereço de reprodução. '
                'Deixe o vídeo tocar por alguns segundos e tente Ctrl+B novamente.')
    return f'Não foi possível baixar {"o áudio" if audio else "o vídeo"}. ' + sanitize(message)[:450]


class _DownloadLogger:
    def debug(self, message): pass
    def warning(self, message): pass
    def error(self, message): pass


class _EngineFailure(VideoDownloadError):
    """yt-dlp itself refused the video, which an outdated engine often explains."""


def download_video(url, platform, folder, progress=lambda message: None, *, direct_url=None, audio=False,
                   notice=None):
    """Download with yt-dlp. `progress` only updates the status bar; `notice` is spoken.

    When the engine refuses the video, the app looks for a newer engine, says so, and
    tries once more; the user hears the outcome either way.
    """
    with _engine_in_use():
        try:
            return _download_once(url, platform, folder, progress, direct_url=direct_url, audio=audio)
        except VideoDownloadError as error:
            if not getattr(error, 'engine_failed', False):
                raise
            updated, note = _refresh_engine_after_failure(notice or progress)
            if not updated:
                if not note:
                    raise
                raise VideoDownloadError(str(error) + note) from error
        return _download_once(url, platform, folder, progress, direct_url=direct_url, audio=audio)


def _download_once(url, platform, folder, progress, *, direct_url=None, audio=False):
    import subprocess
    sources = []
    try:
        sources.append(video_url(url, platform))
    except VideoControlError:
        pass
    # A direct YouTube stream may carry video only; audio downloads use the downloader's format choice.
    direct = None if audio and platform == 'YouTube' else media_url(direct_url, platform)
    get_logger().info('Video download source: platform=%s direct_available=%s direct_accepted=%s',
                      platform, bool(direct_url), bool(direct))
    if direct:
        sources.insert(0, direct)
    if not sources:
        raise VideoDownloadError('Não foi possível identificar um endereço baixável para o vídeo ativo.')
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    
    exe_path = ytdlp_path()

    if not exe_path.is_file():
        if getattr(sys, 'frozen', False):
            raise VideoDownloadError(
                'O motor de downloads incluído não foi encontrado. Reinstale o Accessible Reels.'
            )
        exe_path = YTDLP_EXE_NAME
    else:
        exe_path = str(exe_path)

    for index, source in enumerate(sources):
        try:
            existing_media = {
                path.resolve() for path in folder.iterdir()
                if path.is_file() and path.suffix.lower() in MEDIA_SUFFIXES
            }
            command = [
                exe_path,
                # Some Shorts offer only WebM. Prefer MP4, but never reject a
                # playable, audio-and-video format solely because of its container.
                '-f', AUDIO_FORMAT if audio else 'best[ext=mp4]/best',
                '--no-playlist',
                '-P', str(folder),
                '-o', '%(extractor_key)s - %(title).120B [%(id)s].%(ext)s',
                '--windows-filenames',
                '--no-overwrites',
                '--newline',
                '--no-warnings',
                '--socket-timeout', '20',
                '--retries', '3',
                '--fragment-retries', '3',
                '--fixup', 'never',
                '--color', 'no_color',
                '--print', 'after_move:filepath'
            ]

            if source == direct:
                identifier = hashlib.sha256(source.split('?')[0].encode()).hexdigest()[:16]
                if url:
                    identifier = urlsplit(url).path.rstrip('/').split('/')[-1]
                
                command.extend([
                    '-o', f'{platform} - {platform} {identifier} [{identifier}].mp4'
                ])
                
                referer = 'https://www.tiktok.com/' if platform == 'TikTok' else 'https://www.youtube.com/' if platform == 'YouTube' else 'https://www.instagram.com/'
                command.extend(['--add-header', f'Referer:{referer}'])

            command.append(source)
            
            creationflags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                creationflags=creationflags
            )
            
            final_path = None
            last_percent = -10
            output_lines = []
            
            for line in process.stdout:
                line = line.strip()
                if not line:
                    continue
                output_lines.append(line)
                output_lines = output_lines[-12:]
                match = re.search(r'\[download\]\s+([\d\.]+)%', line)
                if match:
                    percent = float(match.group(1))
                    if percent >= last_percent + 10:
                        last_percent = int(percent)
                        progress(f'Baixando {"áudio" if audio else "vídeo"}: {last_percent}%.')
                elif line.startswith('[download] Destination:'):
                    pass
                elif Path(line).suffix.lower() in MEDIA_SUFFIXES:
                    candidate = Path(line)
                    if candidate.is_absolute() and candidate.is_file():
                        final_path = candidate

            process.wait()
            if process.returncode != 0:
                detail = sanitize(' '.join(output_lines))[:450]
                raise _EngineFailure(
                    'O yt-dlp não conseguiu baixar o vídeo.' + (f' {detail}' if detail else '')
                )
            if final_path is None:
                created_media = [
                    path for path in folder.iterdir()
                    if (path.is_file() and path.resolve() not in existing_media
                        and path.suffix.lower() in MEDIA_SUFFIXES)
                ]
                if created_media:
                    final_path = max(created_media, key=lambda path: path.stat().st_mtime)
            if final_path is None:
                detail = sanitize(' '.join(output_lines))[:450]
                raise VideoDownloadError(
                    'O download terminou sem gerar o arquivo esperado.' + (f' {detail}' if detail else '')
                )

            if audio and final_path.suffix.lower() in {'.mp4', '.m4v'}:
                # Video with sound: keep only its audio track, without re-encoding.
                progress('Extraindo o áudio...')
                try:
                    audio_path = extract_m4a(final_path, final_path.with_suffix('.m4a'))
                except AudioExtractError as error:
                    raise VideoDownloadError(str(error)) from error
                final_path.unlink(missing_ok=True)
                final_path = audio_path

            get_logger().info('%s download completed: platform=%s', 'Audio' if audio else 'Video', platform)
            return final_path
        except Exception as error:
            get_logger().warning('Video download failed: platform=%s kind=%s', platform, type(error).__name__)
            if index + 1 == len(sources):
                final = VideoDownloadError(download_error(error, audio))
                final.engine_failed = isinstance(error, _EngineFailure)
                raise final from error
            progress('Tentando outra forma de baixar o vídeo...')
