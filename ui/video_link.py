"""Recognize pasted video links without opening a separate browser session."""
import re
from urllib.parse import urlsplit

from instagram.search import validate_reel_url
from tiktok.search import validate_search_result_url
from tiktok.video_controls import VideoControlError


def parse_video_link(value):
    value = str(value or '').strip()
    if '://' not in value:
        value = 'https://' + value
    try:
        url = urlsplit(value)
        if (url.scheme != 'https' or url.username is not None or url.password is not None
                or url.port not in (None, 443) or any(c.isspace() for c in value)
                or '\\' in value):
            raise ValueError
        if url.hostname in ('instagram.com', 'www.instagram.com'):
            return 'Instagram', validate_reel_url(value)
        if url.hostname in ('tiktok.com', 'www.tiktok.com'):
            if re.fullmatch(r'/t/[A-Za-z0-9_-]+/?', url.path):
                return 'TikTok', f'https://www.tiktok.com{url.path}'
            return 'TikTok', validate_search_result_url(value)
        if url.hostname == 'live.tiktok.com':
            direct_live = re.match(r'^/(@[\w.-]+)(?:/live)?/?$', url.path)
            if direct_live:
                return 'TikTok', f'https://www.tiktok.com/{direct_live.group(1)}/live'
        if url.hostname in ('vm.tiktok.com', 'vt.tiktok.com') and re.fullmatch(
                r'/[A-Za-z0-9_-]+/?', url.path):
            return 'TikTok', f'https://{url.hostname}{url.path}'
        if url.hostname in ('youtube.com', 'www.youtube.com', 'm.youtube.com'):
            from youtube.search import validate_youtube_url
            return 'YouTube', validate_youtube_url(value)
        # Só páginas de vídeo (/@autor/video/<id>): o resto do Kwai, como a
        # busca ou um perfil, continua abrindo no navegador.
        if url.hostname in ('kwai.com', 'www.kwai.com', 'm.kwai.com') and re.fullmatch(
                r'/@[\w.-]+/video/\d+/?', url.path):
            from kwai.search import validate_kwai_url
            return 'Kwai', validate_kwai_url(value)
    except (ValueError, VideoControlError):
        pass
    raise VideoControlError('Link inválido. Cole um link de vídeo do TikTok, Reel do Instagram, Short do YouTube ou vídeo do Kwai.')
