"""The Kwai page script must answer with the fields ui/app_frame.py reads."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from playwright.sync_api import sync_playwright

from ui.app_frame import MainFrame


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    page = browser.new_page(viewport={"width": 900, "height": 700})
    page.route("https://www.kwai.com/**", lambda route: route.fulfill(content_type="text/html", body='''
      <style>video { display:block; width:500px; height:650px }</style>
      <div class="feed-item">
        <a class="author-name" href="/@ana">@ana</a>
        <p class="video-desc">Gato tocando piano</p>
        <video id="active"></video>
      </div>
    '''))
    page.goto("https://www.kwai.com/@ana/video/123")
    page.evaluate('''() => {
      window.__accessibleTransport = {
        storage: {local: {get: async () => ({}), set: async () => {}}},
        runtime: {onMessage: {addListener: handler => window.kwaiListener = handler}}
      };
      window.command = (action, argument) => new Promise(resolve =>
        window.kwaiListener({action, argument}, {}, resolve));
      const video = document.querySelector('video');
      video.testPaused = true;
      Object.defineProperty(video, 'paused', {get: () => video.testPaused});
      Object.defineProperty(video, 'duration', {get: () => video.testDuration, configurable: true});
      video.testDuration = 60;
      video.pause = () => { video.testPaused = true; };
      video.play = async () => { video.testPaused = false; };
      video.volume = 0.5;
    }''')
    page.add_script_tag(content=(
        Path(__file__).resolve().parents[1] / "ui/web_scripts/kwai.js"
    ).read_text(encoding="utf-8"))
    yield page
    page.close()


def command(page, action, argument=None):
    return page.evaluate("([action, argument]) => window.command(action, argument)", [action, argument])


def announce(platform_action, result):
    """Feed a page answer to the app and return what it announced."""
    frame = SimpleNamespace(platform_data={'Kwai': {}}, _active_name='Kwai', _restore_fields=Mock(),
                            status=Mock(), dispatch=Mock(), _copy_link=Mock())
    MainFrame._result(frame, 'Kwai', platform_action, None, result)
    return frame


def test_toggle_reports_the_real_paused_state(page):
    playing = command(page, 'toggle')
    paused = command(page, 'toggle')
    assert playing == {'ok': True, 'paused': False}
    assert paused == {'ok': True, 'paused': True}
    assert announce('toggle_playback', paused).status.call_args.args[0] == 'Vídeo pausado.'
    assert announce('toggle_playback', playing).status.call_args.args[0] == 'Reproduzindo vídeo.'


@pytest.mark.parametrize('page_action, app_action, announced', [
    ('author', 'read_author', 'Autor: @ana'),
    ('description', 'read_description', 'Descrição: Gato tocando piano'),
])
def test_author_and_description_reach_the_app(page, page_action, app_action, announced):
    result = command(page, page_action)
    assert result['author'] == '@ana'
    assert result['description'] == 'Gato tocando piano'
    assert result['link'] == 'https://www.kwai.com/@ana/video/123'
    assert announce(app_action, result).status.call_args.args[0] == announced


def test_refresh_info_fills_author_description_and_link(page):
    frame = announce('refresh_info', command(page, 'refresh_info'))
    assert frame.platform_data['Kwai'] == {
        'author': '@ana', 'description': 'Gato tocando piano',
        'link': 'https://www.kwai.com/@ana/video/123'}
    frame.status.assert_not_called()


def test_volume_is_a_fraction_announced_as_percent(page):
    result = command(page, 'volume_up')
    assert result == {'ok': True, 'volume': 0.55, 'muted': False}
    assert announce('volume_up', result).status.call_args.args[0] == 'Volume: 55%.'


def test_volume_down_to_zero_mutes(page):
    page.evaluate("document.querySelector('video').volume = 0.05")
    assert command(page, 'volume_down') == {'ok': True, 'volume': 0, 'muted': True}


def test_copy_link_returns_the_link_field(page):
    frame = announce('copy_link', command(page, 'copy_link'))
    frame._copy_link.assert_called_once_with('Kwai', 'https://www.kwai.com/@ana/video/123')


def test_seek_moves_within_the_video(page):
    page.evaluate("document.querySelector('video').currentTime = 10")
    assert command(page, 'seek', 15)['position'] == 25


def test_seek_explains_when_the_duration_is_unknown(page):
    page.evaluate("document.querySelector('video').testDuration = NaN")
    result = command(page, 'seek', 15)
    assert result['ok'] is False
    assert 'ainda não permite' in result['error']


TRANSPORT = '''() => {
  window.__accessibleTransport = {runtime: {onMessage: {addListener: handler => window.kwaiListener = handler}}};
  window.command = (action, argument) => new Promise(resolve =>
    window.kwaiListener({action, argument}, {}, resolve));
}'''
KWAI_SCRIPT = (Path(__file__).resolve().parents[1] / "ui/web_scripts/kwai.js").read_text(encoding="utf-8")

# Layout real da página de vídeo do Kwai: carrossel vertical (Swiper) em que
# as setas trocam o slide e a URL passa a ser a do novo vídeo.
SWIPER_PAGE = '''
  <style>.swiper-slide { height: 650px } video { display:block; width:400px; height:600px }</style>
  <div class="swiper-slide swiper-slide-active" data-path="/@ana/video/1">
    <div class="author-info"><div class="author-name"><div class="name-detail"> ana </div></div>
      <div class="author-desc"><span>Receita de bolo de cen…<span class="more">Mais</span></span></div></div>
    <video></video>
  </div>
  <div class="swiper-slide" data-path="/@bia/video/2">
    <div class="author-info"><div class="author-name"><div class="name-detail">bia</div></div>
      <div class="author-desc"><span>...</span></div></div>
    <video></video>
  </div>
  <script>
    let index = 0;
    const slides = [...document.querySelectorAll('.swiper-slide')];
    document.addEventListener('keydown', event => {
      const next = index + (event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0);
      if (next < 0 || next >= slides.length || next === index) return;
      index = next;
      window.scrollTo(0, slides[index].offsetTop);
      setTimeout(() => history.replaceState(null, '', slides[index].dataset.path), 100);
    });
  </script>
'''


def open_kwai(browser, path, body):
    page = browser.new_page(viewport={"width": 900, "height": 700})
    page.route("https://www.kwai.com/**", lambda route: route.fulfill(
        content_type="text/html; charset=utf-8", body=body))
    page.goto("https://www.kwai.com" + path)
    page.evaluate(TRANSPORT)
    return page


def test_video_page_reads_the_active_slide_and_follows_the_arrows(browser):
    page = open_kwai(browser, "/@ana/video/1", SWIPER_PAGE)
    try:
        page.add_script_tag(content=KWAI_SCRIPT)
        first = command(page, 'refresh_info')
        assert (first['author'], first['description'], first['link']) == (
            'ana', 'Receita de bolo de cen…', 'https://www.kwai.com/@ana/video/1')
        moved = command(page, 'next')
        assert (moved['author'], moved['description'], moved['link']) == (
            'bia', 'Vídeo sem descrição.', 'https://www.kwai.com/@bia/video/2')
        back = command(page, 'previous')
        assert back['link'] == 'https://www.kwai.com/@ana/video/1'
    finally:
        page.close()


def test_video_page_prefers_the_full_caption_kept_by_the_page(browser):
    page = open_kwai(browser, "/@ana/video/1", SWIPER_PAGE)
    try:
        page.evaluate("""() => {
          document.querySelector('.author-desc').__vue__ = {$props: {descript: 'Receita de bolo de cenoura  fofinho'}};
        }""")
        page.add_script_tag(content=KWAI_SCRIPT)
        assert command(page, 'description')['description'] == 'Receita de bolo de cenoura fofinho'
    finally:
        page.close()


def test_feed_moves_to_the_video_page_of_its_first_video(browser):
    page = open_kwai(browser, "/", '''
      <div class="foryou-content">
        <div class="video-card" id="ad-banner"><span class="name">Anúncio</span></div>
        <div class="video-card" id="5219259130624002176"><span class="name">Ana K</span>
          <span class="content-convert">Gato</span><video></video></div>
      </div>
    ''')
    try:
        page.evaluate("""() => {
          document.getElementById('5219259130624002176').__vue__ = {$props: {item: {kwai_id: 'ana.k'}}};
        }""")
        page.add_script_tag(content=KWAI_SCRIPT)
        page.wait_for_url("https://www.kwai.com/@ana.k/video/5219259130624002176")
    finally:
        page.close()


def test_unsupported_action_fails_with_a_clear_message(page):
    result = command(page, 'toggle_like')
    assert result['ok'] is False
    assert 'ainda não está disponível no Kwai' in result['error']
