import pytest

from kwai.search import normalize_kwai_results, validate_kwai_url
from tiktok.video_controls import VideoControlError


@pytest.mark.parametrize('value, url', [
    ('https://www.kwai.com/@ana/video/123?page_source=x', 'https://www.kwai.com/@ana/video/123'),
    ('https://m.kwai.com/@ana/video/123/', 'https://www.kwai.com/@ana/video/123'),
    ('https://kwai.com:443/@ana/video/123', 'https://www.kwai.com/@ana/video/123'),
])
def test_validate_kwai_url_normalizes_to_www(value, url):
    assert validate_kwai_url(value) == url


@pytest.mark.parametrize('value', [
    None, '', 'http://www.kwai.com/@ana/video/123', 'https://www.kwai.com/',
    'https://kwai.com.evil.test/@ana/video/123', 'https://user@www.kwai.com/@ana/video/123',
    'https://www.kwai.com:444/@ana/video/123', 'https://www.tiktok.com/@ana/video/123',
])
def test_validate_kwai_url_rejects_other_links(value):
    with pytest.raises(VideoControlError):
        validate_kwai_url(value)


def test_normalize_kwai_results_keeps_valid_unique_links_in_order():
    results = normalize_kwai_results([
        {'url': 'https://www.kwai.com/@ana/video/1', 'author': ' Ana \n K ', 'description': 'Gato'},
        {'url': 'https://m.kwai.com/@ana/video/1/'},
        {'url': 'https://example.com/@ana/video/2'},
        'texto solto',
        {'url': 'https://www.kwai.com/@bia/video/3'},
    ])
    assert [(item.url, item.author, item.description) for item in results] == [
        ('https://www.kwai.com/@ana/video/1', 'Ana K', 'Gato'),
        ('https://www.kwai.com/@bia/video/3', 'Kwai', 'Vídeo do Kwai'),
    ]


def test_normalize_kwai_results_respects_limit_and_ignores_non_lists():
    values = [{'url': f'https://www.kwai.com/@ana/video/{index}'} for index in range(5)]
    assert len(normalize_kwai_results(values, limit=2)) == 2
    assert normalize_kwai_results({'url': 'https://www.kwai.com/@ana/video/1'}) == ()
