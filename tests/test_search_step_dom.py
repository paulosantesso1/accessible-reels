"""A search read in short steps on a hidden page, the same way in the four networks."""
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1] / 'ui' / 'web_scripts'
TOTAL = 60  # cards the fake search has; ten more appear at each scroll

# How each network draws a search card, for card number i.
CARDS = {
    'tiktok': ('https://www.tiktok.com/search/video?q=gatos',
               "`<div><a href='/@autor${i}/video/${7000000000 + i}'><img alt='Vídeo ${i}'></a></div>`"),
    'instagram': ('https://www.instagram.com/explore/search/keyword/?q=gatos',
                  "`<div><a href='/reel/R${String(i).padStart(4, \"0\")}/'><img></a></div>`"),
    'youtube': ('https://www.youtube.com/results?search_query=gatos',
                "`<ytd-video-renderer><a id='video-title' title='Vídeo ${i}' "
                "href='/shorts/${String(i).padStart(11, \"x\")}'>t</a></ytd-video-renderer>`"),
    'kwai': ('https://www.kwai.com/discover/gatos',
             "`<div class='video-card' id='${5000000000 + i}'><span class='name'>Autor ${i}</span>"
             "<span class='content-convert'>Vídeo ${i}</span></div>`"),
}


def search_page(card):
    return f"""<!doctype html><style>div, ytd-video-renderer {{ display:block; height:300px }}</style>
<main id="list"></main>
<script>
  let shown = 0;
  const more = () => {{
    const end = Math.min({TOTAL}, shown + 10);
    for (let i = shown + 1; i <= end; i++) document.getElementById('list').insertAdjacentHTML('beforeend', {card});
    shown = end;
  }};
  more();
  // Like the networks, more cards appear only when the page is scrolled.
  document.addEventListener('scroll', more, true);
</script>"""


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch()
        yield instance
        instance.close()


@pytest.fixture(params=sorted(CARDS))
def page(browser, request):
    platform = request.param
    url, card = CARDS[platform]
    page = browser.new_page(viewport={'width': 900, 'height': 700})
    page.route('**/*', lambda route: route.fulfill(content_type='text/html', body=search_page(card)))
    page.goto(url)
    page.evaluate((ROOT / 'transport.js').read_text(encoding='utf-8'))
    # The page scripts answer this stand-in instead of the application.
    page.evaluate('''platform => {
      window.__accessibleTransport = {
        storage: {local: {get: async () => ({}), set: async () => {}}},
        runtime: {onMessage: {addListener: fn => { window.listener = fn; }}, sendMessage: async () => ({ok: true})}
      };
      window.command = (action, argument) => new Promise(resolve => window.listener(
        {type: 'accessible-reels-command', platform, action, argument}, {}, resolve));
    }''', platform)
    page.evaluate((ROOT / f'{platform}.js').read_text(encoding='utf-8'))
    page.platform = platform
    yield page
    page.close()


def read_until_done(page, limit, resume=False):
    for _ in range(30):
        step = page.evaluate('argument => command("search_step", argument)', {'limit': limit, 'resume': resume})
        resume = False
        assert step['ok'] is True, step.get('error')
        if step['done']:
            return step['results']
    raise AssertionError('the search never stopped')


def number(item):
    return int(''.join(ch for ch in item['url'] if ch.isdigit())[-4:])


def test_the_search_stops_at_the_limit_and_goes_on_from_there(page):
    first = read_until_done(page, 25)
    assert len(first) == 25
    more = read_until_done(page, 45, resume=True)
    assert len(more) == 45
    # The list only grows at the end: what was already shown keeps its place.
    assert more[:25] == first
    assert [number(item) for item in more] == list(range(1, 46))


def test_the_search_ends_when_the_page_has_no_more(page):
    results = read_until_done(page, 150)
    assert len(results) == TOTAL


def test_instagram_numbers_the_cards_it_cannot_describe(browser):
    url, card = CARDS['instagram']
    page = browser.new_page()
    try:
        page.route('**/*', lambda route: route.fulfill(content_type='text/html', body=search_page(card)))
        page.goto(url)
        page.evaluate((ROOT / 'transport.js').read_text(encoding='utf-8'))
        page.evaluate('''() => {
          const platform = 'instagram';
          window.__accessibleTransport = {storage: {local: {get: async () => ({}), set: async () => {}}},
            runtime: {onMessage: {addListener: fn => { window.listener = fn; }}, sendMessage: async () => ({ok: true})}};
          window.command = (action, argument) => new Promise(resolve => window.listener(
            {type: 'accessible-reels-command', platform, action, argument}, {}, resolve));
        }''')
        page.evaluate((ROOT / 'instagram.js').read_text(encoding='utf-8'))
        results = read_until_done(page, 30)
        assert [item['description'].split(';')[0] for item in results] == [f'Resultado {i}' for i in range(1, 31)]
    finally:
        page.close()
