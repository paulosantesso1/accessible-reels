"""Opening a TikTok video inside the loaded page, through the site's own router."""
from __future__ import annotations

from tests.test_video_dom import browser, install_embedded_tiktok, load_tiktok_page, page  # noqa: F401

# A video page whose "router" draws the video of the new address on popstate,
# a moment later, the way TikTok's React Router does.
VIDEO_PAGE = """<!doctype html><body>
<main id="app"><div id="xgwrapper-0-1111111111"><video style="width:400px;height:500px"
  src="https://v16-webapp.tiktok.com/1111111111.mp4"></video></div></main>
<script>
  window.__reactRouterVersion = '6';
  window.routerDraws = true;
  addEventListener('popstate', () => {
    const match = location.pathname.match(/\\/video\\/(\\d+)/);
    if (!match || !window.routerDraws) return;
    setTimeout(() => {
      document.getElementById('app').innerHTML = `<div id="xgwrapper-0-${match[1]}"><video
        style="width:400px;height:500px" src="https://v16-webapp.tiktok.com/${match[1]}.mp4"></video></div>`;
    }, 300);
  });
</script></body>"""
TARGET = 'https://www.tiktok.com/@bia/video/2222222222'


def open_page(page, body=VIDEO_PAGE):
    load_tiktok_page(page, '/@ana/video/1111111111', body)
    install_embedded_tiktok(page)
    # A full document load would lose this mark.
    page.evaluate('window.sameDocument = true')


def test_the_router_draws_the_video_without_loading_a_new_document(page):
    open_page(page)
    result = page.evaluate('url => command("open_video", url)', TARGET)
    assert result == {'ok': True, 'opened': True}
    assert page.evaluate('location.pathname') == '/@bia/video/2222222222'
    assert page.evaluate('window.sameDocument') is True
    assert page.evaluate("document.querySelector('[id^=xgwrapper-]').id") == 'xgwrapper-0-2222222222'


def test_a_video_the_router_does_not_draw_is_reported_unopened(page):
    open_page(page)
    page.evaluate('window.routerDraws = false')
    # Each reading of the clock jumps ahead, so the wait ends at once.
    page.evaluate("Date.now = (now => { const start = now(); "
                  "return () => start + 2000 * (window.__tick = (window.__tick || 0) + 1); })(Date.now)")
    result = page.evaluate('url => command("open_video", url)', TARGET)
    assert result == {'ok': True, 'opened': False}


def test_a_page_without_the_router_leaves_the_address_to_the_app(page):
    open_page(page, VIDEO_PAGE.replace("window.__reactRouterVersion = '6';", ''))
    result = page.evaluate('url => command("open_video", url)', TARGET)
    assert result == {'ok': True, 'opened': False}
    assert page.evaluate('location.pathname') == '/@ana/video/1111111111'


def test_reopening_the_video_on_screen_needs_no_navigation(page):
    open_page(page)
    result = page.evaluate('url => command("open_video", url)', 'https://www.tiktok.com/@ana/video/1111111111')
    assert result == {'ok': True, 'opened': True}


def test_an_address_outside_tiktok_videos_is_refused(page):
    open_page(page)
    result = page.evaluate('url => command("open_video", url)', 'https://example.com/@bia/video/2222222222')
    assert result['ok'] is False
    assert page.evaluate('location.pathname') == '/@ana/video/1111111111'
