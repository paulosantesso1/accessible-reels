"""Order the comments the page already loaded, by what each network shows of them.

The networks give a comment's age as loose text ("há 2 dias", "3 sem", "3-15")
and its likes as abbreviated counts ("1,2 mil"). Both are read into numbers only
to compare comments with each other; a comment whose value cannot be read goes
to the end instead of being given a made-up position.
"""
from __future__ import annotations

from datetime import datetime, timezone
import re

# (label, key), in the order of the "Ordenar" box. The first is the default.
COMMENT_ORDERS = (
    ('Ordem da rede', 'network'),
    ('Mais recentes', 'newest'),
    ('Mais antigos', 'oldest'),
    ('Mais curtidos', 'most_liked'),
)
ORDER_ANNOUNCEMENTS = {
    'network': 'Comentários na ordem da rede.',
    'newest': 'Comentários ordenados por mais recentes.',
    'oldest': 'Comentários ordenados por mais antigos.',
    'most_liked': 'Comentários ordenados por mais curtidos.',
}
ORDER_UNAVAILABLE = {
    'newest': 'Não foi possível ordenar por mais recentes: esta rede não mostrou a data dos comentários.',
    'oldest': 'Não foi possível ordenar por mais antigos: esta rede não mostrou a data dos comentários.',
    'most_liked': 'Não foi possível ordenar por mais curtidos: esta rede não mostrou as curtidas dos comentários.',
}

_UNIT_SECONDS = {}
for _seconds, _names in (
        (1, 's seg segs segundo segundos sec secs second seconds'),
        (60, 'm min mins minuto minutos minute minutes'),
        (3600, 'h hr hrs hora horas hour hours'),
        (86400, 'd dia dias day days'),
        (604800, 'sem sems semana semanas w wk wks week weeks'),
        (2592000, 'mes mês meses mo mos month months'),
        (31536000, 'a ano anos y yr yrs year years')):
    for _name in _names.split():
        _UNIT_SECONDS[_name] = _seconds
_NOW_WORDS = ('agora', 'just now', 'now', 'neste momento')
_COUNT_SCALES = {'mil': 1_000, 'k': 1_000, 'mi': 1_000_000, 'm': 1_000_000, 'bi': 1_000_000_000, 'b': 1_000_000_000}


def _now(now):
    return now if now is not None else datetime.now(timezone.utc)


def comment_age(raw, now=None):
    """Seconds since the comment was written, or None when the text does not say."""
    now = _now(now)
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return _age_of_timestamp(raw, now)
    text = ' '.join(str(raw).lower().split())
    if not text:
        return None
    if re.fullmatch(r'\d{10,13}', text):
        return _age_of_timestamp(int(text), now)
    if 't' in text and re.match(r'\d{4}-\d{2}-\d{2}t', text):
        try:
            moment = datetime.fromisoformat(text.upper().replace('Z', '+00:00'))
        except ValueError:
            return None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return max(0.0, (now - moment).total_seconds())
    dated = re.fullmatch(r'(?:(\d{4})-)?(\d{1,2})-(\d{1,2})', text)
    if dated:
        # TikTok shows older comments as "3-15", or "2023-3-15" for another year.
        year, month, day = (int(part) if part else None for part in dated.groups())
        try:
            moment = datetime(year or now.year, month, day, tzinfo=timezone.utc)
            if year is None and moment > now:
                moment = moment.replace(year=now.year - 1)
        except ValueError:
            return None
        return max(0.0, (now - moment).total_seconds())
    if any(word in text for word in _NOW_WORDS):
        return 0.0
    relative = re.search(r'(\d+)\s*([a-zê]+)', text)
    if relative and relative.group(2) in _UNIT_SECONDS:
        return float(int(relative.group(1)) * _UNIT_SECONDS[relative.group(2)])
    return None


def _age_of_timestamp(value, now):
    if value <= 0:
        return None
    seconds = value / 1000 if value > 1e11 else value
    return max(0.0, now.timestamp() - seconds)


def like_count(raw):
    """Likes as a number, or None when the page showed none."""
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, (int, float)):
        return int(raw) if raw >= 0 else None
    text = ' '.join(str(raw).lower().split())
    match = re.search(r'(\d+(?:[.,]\d+)*)\s*(mil|mi|bi|k|m|b)?\b', text)
    if not match:
        return None
    number, scale = match.groups()
    if scale:
        # "1,2 mil" and "1.2K": with a scale the separator is a decimal point.
        return int(round(float(number.replace(',', '.')) * _COUNT_SCALES[scale]))
    return int(re.sub(r'[.,]', '', number))


def is_reply(item):
    text = str(item.get('text') or '')
    return text.startswith('[Resposta]') or text.startswith('↳')


def _words(value):
    return ' '.join(str(value or '').split()).lower()


def find_posted_comment(items, posted):
    """Index of the comment that is exactly the text just published, or None.

    A listed comment is "author: text", a reply starts with its mark and may start
    with the "@author" it answers. Only those may come before the published text:
    "ok" must not be found inside someone else's "tá ok".
    """
    wanted = _words(posted)
    if not wanted:
        return None
    pattern = re.compile(r'(?:(?:\[resposta\]|↳)\s*)?(?:[^:]+: )?(?:@\S+ )?' + re.escape(wanted))
    return next((index for index, item in enumerate(items)
                 if pattern.fullmatch(_words(item.get('text')))), None)


def order_has_data(items, order, now=None):
    """Whether any comment carries what this order compares."""
    if order == 'network':
        return True
    read = like_count if order == 'most_liked' else (lambda raw: comment_age(raw, now))
    field = 'likes' if order == 'most_liked' else 'time'
    return any(read(item.get(field)) is not None for item in items if not is_reply(item))


def sort_comments(items, order, now=None):
    """Return the comments in the chosen order.

    Replies stay right under the comment they answer, so a thread is not torn
    apart; comments without the compared value keep their place at the end.
    """
    items = list(items)
    if order == 'network' or not order_has_data(items, order, now):
        return items
    now = _now(now)
    threads = []
    for item in items:
        if is_reply(item) and threads:
            threads[-1].append(item)
        else:
            threads.append([item])

    def key(indexed):
        index, thread = indexed
        head = thread[0]
        if order == 'most_liked':
            value = like_count(head.get('likes'))
            rank = -value if value is not None else 0
        else:
            value = comment_age(head.get('time'), now)
            rank = (value if order == 'newest' else -value) if value is not None else 0
        return (value is None, rank, index)

    ordered = sorted(enumerate(threads), key=key)
    return [item for _index, thread in ordered for item in thread]


def comment_time_text(raw):
    """The comment's date as the network showed it, readable in the details."""
    if isinstance(raw, bool) or raw is None:
        return ''
    text = ' '.join(str(raw).split())
    if isinstance(raw, (int, float)) or re.fullmatch(r'\d{10,13}', text):
        value = float(text)
        try:
            return datetime.fromtimestamp(value / 1000 if value > 1e11 else value).strftime('%d/%m/%Y %H:%M')
        except (OverflowError, OSError, ValueError):
            return ''
    dated = re.fullmatch(r'(?:(\d{4})-)?(\d{1,2})-(\d{1,2})', text)
    if dated:
        # "3-15" would be read as "3 dash 15"; a date reads as a date.
        year, month, day = dated.groups()
        return f'{int(day)}/{int(month)}' + (f'/{year}' if year else '')
    if re.match(r'\d{4}-\d{2}-\d{2}[Tt]', text):
        try:
            moment = datetime.fromisoformat(text.upper().replace('Z', '+00:00'))
        except ValueError:
            return text
        if moment.tzinfo is not None:
            moment = moment.astimezone()
        return moment.strftime('%d/%m/%Y %H:%M')
    return text
