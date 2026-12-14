from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit


class VideoControlError(RuntimeError):
    """Falha controlada ao localizar ou comandar o vídeo atual."""


def select_current_url(video_url: Any, page_url: Any) -> str:
    """Retorna somente uma URL canônica de vídeo TikTok, sem rastreamento."""
    base = page_url.strip() if isinstance(page_url, str) else ""
    candidate = video_url.strip() if isinstance(video_url, str) else ""
    if not candidate:
        raise VideoControlError("Não foi possível identificar o link do vídeo atual")
    absolute = urljoin(base or "https://www.tiktok.com/", candidate)
    parsed = urlsplit(absolute)
    hostname = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not (
        hostname == "tiktok.com" or hostname.endswith(".tiktok.com")
    ):
        raise VideoControlError("Não foi possível identificar o link do vídeo atual")
    match = re.search(r"/(@[^/?#]+)/video/(\d+)", parsed.path)
    if match:
        path = f"/{match.group(1)}/video/{match.group(2)}"
        return urlunsplit(("https", "www.tiktok.com", path, "", ""))
    live_match = re.match(r"^/(@[\w.-]+)/live/?$", parsed.path)
    if live_match:
        return f"https://www.tiktok.com/{live_match.group(1)}/live"
    if hostname == "live.tiktok.com":
        sub_match = re.match(r"^/(@[\w.-]+)(?:/live)?/?$", parsed.path)
        if sub_match:
            return f"https://www.tiktok.com/{sub_match.group(1)}/live"
    raise VideoControlError("Não foi possível identificar o link do vídeo atual")
