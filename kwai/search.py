from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from tiktok.search import SearchResult
from tiktok.video_controls import VideoControlError

# Primeira versão do suporte ao Kwai. O formato exato das URLs de vídeo do Kwai
# ainda será ajustado com testes no app; por isso a validação aceita qualquer
# caminho de vídeo nos domínios do Kwai, apenas garantindo segurança (https etc.).
_KWAI_HOSTS = {"kwai.com", "www.kwai.com", "m.kwai.com"}


def validate_kwai_url(value: Any) -> str:
    """Valida e normaliza um link de vídeo do Kwai."""
    try:
        url = urlsplit(str(value or ""))
        if (
            url.scheme != "https"
            or url.hostname not in _KWAI_HOSTS
            or url.username is not None or url.password is not None
            or url.port not in {None, 443}
        ):
            raise ValueError
        path = url.path.rstrip("/")
        if not path:
            raise ValueError
    except ValueError as exc:
        raise VideoControlError("O link não é um vídeo do Kwai válido.") from exc
    return f"https://www.kwai.com{path}"


def normalize_kwai_results(values: Any, limit: int = 50) -> tuple[SearchResult, ...]:
    """Mantém só os links de vídeo válidos devolvidos pela página do Kwai."""
    if not isinstance(values, list):
        return ()
    results: list[SearchResult] = []
    seen: set[str] = set()
    for value in values:
        if not isinstance(value, dict):
            continue
        try:
            url = validate_kwai_url(value.get("url"))
        except VideoControlError:
            continue
        if url in seen:
            continue
        seen.add(url)
        results.append(SearchResult(
            url,
            " ".join(str(value.get("author") or "Kwai").split()),
            " ".join(str(value.get("description") or "Vídeo do Kwai").split()),
        ))
        if len(results) >= limit:
            break
    return tuple(results)
