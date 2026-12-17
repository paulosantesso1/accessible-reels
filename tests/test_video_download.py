import json
from pathlib import Path
from unittest.mock import MagicMock, Mock

import wx


import pytest



from video_download import (
    VideoDownloadError, bundled_ytdlp_path, download_error, download_video, load_download_folder,
    media_url, save_download_folder, update_ytdlp,
)
from ui.download_controls import DownloadControlsMixin





def test_folder_persists(tmp_path):
    folder = save_download_folder(tmp_path / 'videos', local_app_data=tmp_path)

    assert folder.is_dir()

    assert load_download_folder(local_app_data=tmp_path) == folder


def test_saving_folder_preserves_update_preference(tmp_path):
    settings = tmp_path / 'Accessible Reels' / 'download-settings.json'
    settings.parent.mkdir()
    settings.write_text(json.dumps({'check_ytdlp_updates': False}), encoding='utf-8')

    save_download_folder(tmp_path / 'videos', local_app_data=tmp_path)

    assert json.loads(settings.read_text(encoding='utf-8')) == {
        'check_ytdlp_updates': False,
        'folder': str((tmp_path / 'videos').resolve()),
    }




@pytest.mark.parametrize('url', ['blob:https://www.instagram.com/123', 'file:///video.mp4',

                                'https://cdninstagram.com.evil.test/a.mp4', 'https://user@cdninstagram.com/a'])

def test_invalid_direct_sources(url):

    assert media_url(url, 'Instagram') is None





def test_download_errors_are_readable():

    assert '\x1b' not in download_error('\x1b[0;31mERROR:\x1b[0m failed')

    message = download_error('\x1b[0;31mERROR:\x1b[0m Unexpected response from webpage request; yt-dlp -U')

    assert 'Ctrl+B' in message

    assert 'yt-dlp -U' not in message





def test_tiktok_play_endpoint_is_media_but_feed_is_not():

    url = 'https://www.tiktok.com/aweme/v1/play/?video_id=example'

    assert media_url(url, 'TikTok') == url

    assert media_url('https://www.tiktok.com/foryou', 'TikTok') is None

    prime = 'https://v16-webapp-prime.us.tiktok.com/video/tos/useast5/example?signature=test'

    assert media_url(prime, 'TikTok') == prime

    assert media_url('https://v16-webapp-prime.us.tiktok.com/foryou', 'TikTok') is None

    assert media_url('https://v16-webapp-prime.us.tiktok.com.evil.test/video/tos/example', 'TikTok') is None





@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_ctrl_b_resolves_fresh_feed_video(platform):
    frame = Mock(_download_busy=False, _active_name=platform)
    frame.activities.GetSelection.return_value = 0
    client = Mock(pending=None)
    frame.clients = {platform: client}
    DownloadControlsMixin.start_video_download(frame)
    assert client.execute.call_args.args[:2] == ('download_link', None)
    result = {'ok': True, 'link': 'fresh-video'}
    client.execute.call_args.args[2](result)
    frame._download_resolved.assert_called_once_with(platform, result, False)


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_cancel_folder_releases_download(platform):
    frame = Mock(_closing_app=False, _download_folder=None, _download_busy=True)
    frame.choose_download_file.return_value = None
    DownloadControlsMixin._download_resolved(frame, platform, {'ok': True, 'link': 'video'})
    assert frame._download_busy is False


def test_no_duplicate_download():
    frame = Mock(_download_busy=True)
    DownloadControlsMixin.start_video_download(frame)
    frame.current.assert_not_called()


def test_progress_does_not_interrupt_speech():
    frame = Mock(_closing_app=False)
    DownloadControlsMixin._download_progress(frame, 'Baixando: 50%.')
    frame.SetStatusText.assert_called_once_with('Baixando: 50%.')
    frame.status.assert_not_called()


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_download_asks_folder_even_when_previously_saved(platform, tmp_path):
    frame = Mock(_closing_app=False, _download_folder=tmp_path, _download_busy=True)
    frame.choose_download_file.return_value = None
    DownloadControlsMixin._download_resolved(frame, platform, {'ok': True, 'link': 'video'})
    frame.choose_download_file.assert_called_once()
    frame._start_download_worker.assert_not_called()
    assert frame._download_busy is False








from unittest.mock import patch

def test_subprocess_parses_progress_and_returns_path(tmp_path):
    output_file = tmp_path / "video.mp4"
    output_file.touch()

    # Simulando a saída do terminal do yt-dlp.exe
    fake_stdout = [
        "[download] Destination: video.f137.mp4\n",
        "[download]  10.0% of ~ 10.00MiB at  1.00MiB/s ETA 00:10\n",
        "[download]  25.5% of ~ 10.00MiB at  1.00MiB/s ETA 00:08\n",
        "[download] 100.0% of ~ 10.00MiB at  1.00MiB/s ETA 00:00\n",
        f"{output_file}\n"
    ]

    mock_process = Mock()
    mock_process.stdout = fake_stdout
    mock_process.returncode = 0

    progress = Mock()
    
    with patch("subprocess.Popen", return_value=mock_process) as mock_popen:
        result = download_video("https://www.instagram.com/reel/ABC/", "Instagram", tmp_path, progress)

    # Verifica se acionou o subprocess.Popen
    assert mock_popen.called
    command = mock_popen.call_args.args[0]
    assert "--newline" in command
    assert "--print" in command
    assert "after_move:filepath" in command
    assert "best[ext=mp4]/best" in command

    # Verifica se extraiu a porcentagem
    progress.assert_any_call("Baixando vídeo: 10%.")
    progress.assert_any_call("Baixando vídeo: 25%.")
    progress.assert_any_call("Baixando vídeo: 100%.")

    # Verifica o caminho final
    assert result == output_file


def test_subprocess_fails_gracefully(tmp_path):
    mock_process = Mock()
    mock_process.stdout = ["[download] ERROR: Falha de rede\n"]
    mock_process.returncode = 1

    with patch("subprocess.Popen", return_value=mock_process):
        with pytest.raises(VideoDownloadError, match="O yt-dlp não conseguiu baixar o vídeo.*Falha de rede"):
            download_video("https://www.tiktok.com/@user/video/123", "TikTok", tmp_path)


def test_frozen_app_does_not_fall_back_to_path_when_ytdlp_bundle_is_missing(tmp_path):
    with patch("sys.frozen", True, create=True), patch("sys.executable", str(tmp_path / "Accessible Reels.exe")), \
         patch("subprocess.Popen") as popen:
        with pytest.raises(VideoDownloadError, match="motor de downloads incluído não foi encontrado"):
            download_video("https://www.youtube.com/shorts/AbCdEfGhI_j", "YouTube", tmp_path / "videos")

    popen.assert_not_called()


def test_frozen_app_finds_ytdlp_inside_pyinstaller_internal_directory(tmp_path):
    bundle = tmp_path / "_internal"
    bundle.mkdir()
    executable = bundle / "yt-dlp.exe"
    executable.write_bytes(b"bundle")
    with patch("sys.executable", str(tmp_path / "Accessible Reels.exe")), \
         patch("sys._MEIPASS", str(bundle), create=True):
        assert bundled_ytdlp_path("yt-dlp.exe") == executable


def test_ytdlp_update_raises_when_process_returns_failure():
    process = Mock(returncode=1, stdout='', stderr='arquivo sem permissão')
    with patch('subprocess.run', return_value=process):
        with pytest.raises(VideoDownloadError, match='arquivo sem permissão'):
            update_ytdlp('yt-dlp.exe')


def test_subprocess_finds_media_when_ytdlp_does_not_print_the_path(tmp_path):
    output_file = tmp_path / "downloaded.mp4"
    mock_process = Mock()
    mock_process.stdout = ["[download] 100.0% of 1.00MiB\n"]
    mock_process.returncode = 0
    mock_process.wait.side_effect = output_file.touch

    with patch("subprocess.Popen", return_value=mock_process):
        result = download_video("https://www.youtube.com/shorts/AbCdEfGhI_j", "YouTube", tmp_path)

    assert result == output_file


def test_download_keeps_the_extension_of_the_downloaded_video(tmp_path):
    frame = Mock(_closing_app=False)
    destination = tmp_path / "Short escolhido.mp4"

    def fake_download(_link, _name, folder, *_args, **_kwargs):
        downloaded = Path(folder) / "Short.webm"
        downloaded.touch()
        return downloaded

    with patch("ui.download_controls.download_video", side_effect=fake_download), \
         patch("ui.download_controls.wx.CallAfter", side_effect=lambda callback, *args: callback(*args)):
        DownloadControlsMixin._download_worker(frame, "YouTube", "https://www.youtube.com/shorts/AbCdEfGhI_j",
                                               None, tmp_path, destination)

    frame._download_finished.assert_called_once_with(tmp_path / "Short escolhido.webm", None)


def test_changed_extension_requires_confirmation_before_overwrite(tmp_path):
    frame = Mock(_closing_app=False)
    downloaded = tmp_path / 'temporary.webm'
    downloaded.write_text('new', encoding='utf-8')
    destination = tmp_path / 'chosen.mp4'
    existing = tmp_path / 'chosen.webm'
    existing.write_text('existing', encoding='utf-8')
    dialog = MagicMock()
    dialog.__enter__.return_value.ShowModal.return_value = wx.ID_NO

    with patch('ui.download_controls.wx.MessageDialog', return_value=dialog):
        DownloadControlsMixin._finalize_download(frame, downloaded, destination)

    assert existing.read_text(encoding='utf-8') == 'existing'
    assert not downloaded.exists()
    frame._download_finished.assert_called_once()
    path, error = frame._download_finished.call_args.args
    assert path is None
    assert 'preservado' in error


def audio_process(*lines, returncode=0):
    process = Mock()
    process.stdout = [f"{line}\n" for line in lines]
    process.returncode = returncode
    return process


def test_audio_download_asks_for_the_best_audio_stream_and_reports_audio_progress(tmp_path):
    from video_download import AUDIO_FORMAT
    output = tmp_path / "Short.m4a"
    output.touch()
    progress = Mock()
    with patch("subprocess.Popen", return_value=audio_process("[download]  40.0% of 1MiB", str(output))) as popen:
        result = download_video("https://www.youtube.com/shorts/AbCdEfGhI_j", "YouTube", tmp_path, progress, audio=True)
    command = popen.call_args.args[0]
    assert command[command.index("-f") + 1] == AUDIO_FORMAT
    progress.assert_any_call("Baixando áudio: 40%.")
    assert result == output


def test_audio_of_a_muxed_video_is_extracted_and_the_video_removed(tmp_path):
    from test_audio_extract import synthetic_mp4
    video = tmp_path / "TikTok - clip [1].mp4"
    expected_audio = synthetic_mp4(video)
    progress = Mock()
    with patch("subprocess.Popen", return_value=audio_process(str(video))):
        result = download_video("https://www.tiktok.com/@ana/video/1234567890123456789", "TikTok",
                               tmp_path, progress, audio=True)
    assert result == tmp_path / "TikTok - clip [1].m4a" and result.is_file()
    assert not video.exists()
    assert expected_audio in result.read_bytes()
    progress.assert_any_call("Extraindo o áudio...")


def test_audio_that_cannot_be_extracted_reports_a_clear_error(tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"not an mp4 at all")
    with patch("subprocess.Popen", return_value=audio_process(str(video))):
        with pytest.raises(VideoDownloadError, match="áudio"):
            download_video("https://www.instagram.com/reel/ABC/", "Instagram", tmp_path, audio=True)


def test_youtube_audio_never_uses_the_page_stream_that_may_be_video_only(tmp_path):
    output = tmp_path / "Short.m4a"
    output.touch()
    with patch("subprocess.Popen", return_value=audio_process(str(output))) as popen:
        download_video("https://www.youtube.com/shorts/AbCdEfGhI_j", "YouTube", tmp_path,
                       direct_url="https://rr1---sn-x.googlevideo.com/videoplayback?id=1", audio=True)
    assert "googlevideo" not in " ".join(popen.call_args.args[0])
    assert popen.call_args.args[0][-1].startswith("https://www.youtube.com/shorts/")


def test_audio_errors_talk_about_audio():
    assert download_error("boom", audio=True).startswith("Não foi possível baixar o áudio.")
    assert download_error("boom").startswith("Não foi possível baixar o vídeo.")


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_audio_download_command_reaches_the_dialog_and_the_worker(platform, tmp_path):
    frame = Mock(_download_busy=False, _active_name=platform)
    frame.activities.GetSelection.return_value = 0
    client = Mock(pending=None)
    frame.clients = {platform: client}
    DownloadControlsMixin.start_audio_download(frame)
    frame.start_video_download.assert_called_once_with(audio=True)

    frame = Mock(_closing_app=False, _download_busy=True)
    frame.clients = {platform: Mock()}
    frame.choose_download_file.return_value = tmp_path / "escolhido.m4a"
    with patch('ui.download_controls.BrowserDownload') as browser_download:
        DownloadControlsMixin._download_resolved(frame, platform, {"ok": True, "link": "l", "media_url": "https://x"}, True)
    frame.choose_download_file.assert_called_once_with(platform, {"ok": True, "link": "l", "media_url": "https://x"}, True)
    if platform == "YouTube":
        assert frame._start_download_worker.call_args.args[-1] is True  # YouTube audio skips the page stream
    else:
        browser_download.assert_called_once()


def test_audio_flag_reaches_the_download_engine(tmp_path):
    frame = Mock(_closing_app=False)
    destination = tmp_path / "Áudio.m4a"

    def fake_download(_link, _name, folder, *_args, **kwargs):
        assert kwargs["audio"] is True
        downloaded = Path(folder) / "Short.m4a"
        downloaded.touch()
        return downloaded

    with patch("ui.download_controls.download_video", side_effect=fake_download), \
         patch("ui.download_controls.wx.CallAfter", side_effect=lambda callback, *args: callback(*args)):
        DownloadControlsMixin._download_worker(frame, "YouTube", "https://www.youtube.com/shorts/AbCdEfGhI_j",
                                               None, tmp_path, destination, True)

    frame._download_finished.assert_called_once_with(tmp_path / "Áudio.m4a", None)


def test_live_stream_audio_download_is_also_blocked():
    frame = Mock(_closing_app=False, _download_busy=True)
    DownloadControlsMixin._download_resolved(frame, 'TikTok', {'ok': True, 'link': 'https://www.tiktok.com/@ana/live'}, audio=True)
    assert frame._download_busy is False
    frame.choose_download_file.assert_not_called()
    frame.status.assert_called_once_with('Não é possível baixar uma transmissão ao vivo em andamento.')


# --- Download engine self-update -------------------------------------------------------------

import sys

import video_download


@pytest.fixture
def engine(tmp_path, monkeypatch):
    """An installed app with its bundled engine, and no failure-update cooldown left over."""
    exe = tmp_path / "yt-dlp.exe"
    exe.write_bytes(b"engine")
    monkeypatch.setattr(video_download, "ytdlp_path", lambda: exe)
    monkeypatch.setattr(video_download, "_last_failure_update", None)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    return exe


def update_process(stdout="Updated yt-dlp to stable@2026.12.10", returncode=0):
    return Mock(returncode=returncode, stdout=stdout, stderr="")


def saved_settings(tmp_path):
    return json.loads((tmp_path / "Accessible Reels" / "download-settings.json").read_text(encoding="utf-8"))


def test_engine_updates_silently_once_a_day_and_remembers_when(engine, tmp_path):
    with patch("subprocess.run", return_value=update_process()) as run:
        thread = video_download.auto_update_ytdlp(local_app_data=tmp_path, clock=lambda: 1000.0)
        thread.join(5)
    assert run.call_args.args[0] == [str(engine), "-U"]
    assert run.call_args.kwargs["timeout"] == video_download.YTDLP_UPDATE_TIMEOUT
    assert saved_settings(tmp_path)["ytdlp_last_update_check"] == 1000.0

    later = 1000.0 + video_download.YTDLP_UPDATE_INTERVAL - 1
    assert video_download.auto_update_ytdlp(local_app_data=tmp_path, clock=lambda: later) is None


def test_engine_update_is_due_again_after_a_day(engine, tmp_path):
    video_download.save_download_settings({"ytdlp_last_update_check": 0.0}, local_app_data=tmp_path)
    with patch("subprocess.run", return_value=update_process()):
        thread = video_download.auto_update_ytdlp(
            local_app_data=tmp_path, clock=lambda: float(video_download.YTDLP_UPDATE_INTERVAL))
        assert thread is not None
        thread.join(5)


def test_engine_does_not_update_by_itself_when_the_setting_is_off(engine, tmp_path):
    video_download.save_download_settings({"check_ytdlp_updates": False}, local_app_data=tmp_path)
    with patch("subprocess.run") as run:
        assert video_download.auto_update_ytdlp(local_app_data=tmp_path) is None
    run.assert_not_called()


def test_engine_is_not_rewritten_when_running_from_source(engine, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    with patch("subprocess.run") as run:
        assert video_download.auto_update_ytdlp(local_app_data=tmp_path) is None
    run.assert_not_called()


def test_failed_background_update_stays_quiet_and_retries_next_time(engine, tmp_path):
    with patch("subprocess.run", return_value=update_process("sem internet", returncode=1)):
        video_download.auto_update_ytdlp(local_app_data=tmp_path, clock=lambda: 1000.0).join(5)
    assert "ytdlp_last_update_check" not in video_download.load_download_settings(local_app_data=tmp_path)


def test_background_update_steps_aside_while_a_download_runs(engine, tmp_path, monkeypatch):
    monkeypatch.setattr(video_download, "_active_downloads", 1)
    with patch("subprocess.run") as run:
        video_download.auto_update_ytdlp(local_app_data=tmp_path).join(5)
    run.assert_not_called()


def test_stuck_engine_update_gives_up_with_a_readable_error():
    import subprocess
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired("yt-dlp", 60)):
        with pytest.raises(VideoDownloadError, match="demorou demais"):
            update_ytdlp("yt-dlp.exe")


def test_download_waits_only_briefly_for_an_update_in_progress(tmp_path, monkeypatch):
    monkeypatch.setattr(video_download, "DOWNLOAD_WAIT_FOR_UPDATE", 0.05)
    output = tmp_path / "video.mp4"
    output.touch()
    video_download._engine_update_lock.acquire()
    try:
        with patch("subprocess.Popen", return_value=audio_process(str(output))):
            assert download_video("https://www.instagram.com/reel/ABC/", "Instagram", tmp_path) == output
    finally:
        video_download._engine_update_lock.release()


def test_refused_download_updates_the_engine_says_so_and_tries_again(engine, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    output = tmp_path / "video.mp4"
    refused = audio_process("ERROR: Unsupported URL", returncode=1)
    worked = audio_process(str(output))
    worked.wait.side_effect = output.touch
    notice = Mock()
    with patch("subprocess.Popen", side_effect=[refused, worked]) as popen, \
         patch("subprocess.run", return_value=update_process()):
        result = download_video("https://www.tiktok.com/@ana/video/1234567890123456789", "TikTok",
                                tmp_path, notice=notice)
    assert result == output
    assert popen.call_count == 2
    assert [call.args[0] for call in notice.call_args_list] == [
        "O download falhou. Verificando se há atualização do motor de download...",
        "Motor de download atualizado. Tentando baixar novamente...",
    ]


def test_refused_download_with_an_up_to_date_engine_says_so_in_the_error(engine, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    notice = Mock()
    with patch("subprocess.Popen", return_value=audio_process("ERROR: Unsupported URL", returncode=1)) as popen, \
         patch("subprocess.run", return_value=update_process("yt-dlp is up to date (stable@2026.12.10)")):
        with pytest.raises(VideoDownloadError, match="já está na versão mais recente"):
            download_video("https://www.tiktok.com/@ana/video/1234567890123456789", "TikTok",
                           tmp_path, notice=notice)
    assert popen.call_count == 1
    notice.assert_called_once()


def test_refused_download_when_the_update_fails_tells_the_user(engine, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with patch("subprocess.Popen", return_value=audio_process("ERROR: Unsupported URL", returncode=1)), \
         patch("subprocess.run", return_value=update_process("sem internet", returncode=1)):
        with pytest.raises(VideoDownloadError, match="Não foi possível atualizar o motor"):
            download_video("https://www.tiktok.com/@ana/video/1234567890123456789", "TikTok", tmp_path,
                           notice=Mock())


def test_engine_is_checked_again_only_after_a_pause_when_downloads_keep_failing(engine, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with patch("subprocess.Popen", side_effect=lambda *a, **k: audio_process("ERROR: x", returncode=1)), \
         patch("subprocess.run", return_value=update_process("yt-dlp is up to date")) as run:
        for _ in range(3):
            with pytest.raises(VideoDownloadError):
                download_video("https://www.tiktok.com/@ana/video/1234567890123456789", "TikTok", tmp_path,
                               notice=Mock())
    assert run.call_count == 1


def test_missing_file_errors_do_not_trigger_an_engine_update(engine, tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with patch("subprocess.Popen", return_value=audio_process("[download] 100%")), \
         patch("subprocess.run") as run:
        with pytest.raises(VideoDownloadError, match="sem gerar o arquivo"):
            download_video("https://www.tiktok.com/@ana/video/1234567890123456789", "TikTok", tmp_path,
                           notice=Mock())
    run.assert_not_called()


def test_settings_saved_from_two_threads_keep_both_values(tmp_path):
    import threading
    keys = [f"key{index}" for index in range(20)]
    threads = [threading.Thread(target=video_download.save_download_settings, args=({key: True},),
                                kwargs={"local_app_data": tmp_path}) for key in keys]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert set(keys) <= set(saved_settings(tmp_path))


def test_engine_update_messages_are_spoken_not_only_shown():
    frame = Mock(_closing_app=False)
    with patch("ui.download_controls.wx.CallAfter", side_effect=lambda callback, *args: callback(*args)):
        DownloadControlsMixin._download_say(frame, "Motor de download atualizado.")
    frame._download_spoken.assert_called_once_with("Motor de download atualizado.")
    DownloadControlsMixin._download_spoken(frame, "Motor de download atualizado.")
    frame.status.assert_called_once_with("Motor de download atualizado.")
