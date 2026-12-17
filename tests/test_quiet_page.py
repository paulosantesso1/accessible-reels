"""A page opened only to list videos plays nothing, from its first moment."""
import base64
import io
import wave
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from playwright.sync_api import sync_playwright

from ui.app_frame import MainFrame
from ui.webview_client import QUIET_START, WebViewClient

TRANSPORT = Path('ui/web_scripts/transport.js').read_text(encoding='utf-8')
HOME, SEARCH = 'https://www.tiktok.com/foryou', 'https://www.tiktok.com/search/video?q=gatos'


def sound():
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(1)
        out.setframerate(8000)
        out.writeframes(b'\x80' * 80000)
    return 'data:audio/wav;base64,' + base64.b64encode(buffer.getvalue()).decode()


@pytest.fixture(scope='module')
def browser():
    with sync_playwright() as playwright:
        # The embedded page is allowed to start by itself; the test browser must be too.
        instance = playwright.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
        yield instance
        instance.close()


def open_site(browser, script):
    """A site whose every page starts a video by itself, as the feed does."""
    page = browser.new_context().new_page()
    html = f'<audio id="media" autoplay muted loop src="{sound()}"></audio>'
    page.route('**/*', lambda route: route.fulfill(body=html, content_type='text/html'))
    page.add_init_script(script)
    return page


def paused(page):
    page.wait_for_timeout(400)
    return page.eval_on_selector('#media', 'media => media.paused')


def write(page, quiet, apply):
    """Run on the page exactly what the app sends to it."""
    client = WebViewClient(Mock(), 'TikTok', Mock(), Mock())
    client.view.GetCurrentURL.return_value = HOME
    client.quiet = quiet
    client._write_quiet(apply=apply)
    page.evaluate(client.view.RunScriptAsync.call_args.args[0])


def test_the_listing_page_is_silent_and_the_next_video_plays(browser):
    page = open_site(browser, TRANSPORT)
    page.goto(HOME)
    assert paused(page) is False  # the problem being avoided
    write(page, True, True)
    assert paused(page) is True
    page.goto(SEARCH)
    assert paused(page) is True
    page.evaluate("document.querySelector('#media').play().catch(() => {})")
    assert paused(page) is True  # the site insisting does not help it
    write(page, False, False)
    assert paused(page) is True  # the page being left is not woken up
    page.goto(HOME)
    assert paused(page) is False


def test_the_first_page_of_a_new_view_is_already_silent(browser):
    page = open_site(browser, QUIET_START + '\n' + TRANSPORT)
    page.goto(HOME)
    assert paused(page) is True
    write(page, False, True)
    page.evaluate("document.querySelector('#media').play()")
    assert paused(page) is False


def make_client():
    client = WebViewClient(Mock(), 'TikTok', Mock(), Mock())
    client.view.GetCurrentURL.return_value = HOME
    return client


def test_silence_is_written_before_leaving_the_page():
    client = make_client()
    client.navigate(SEARCH, quiet=True)
    assert [call[0] for call in client.view.method_calls if call[0] in ('RunScriptAsync', 'LoadURL')] == [
        'RunScriptAsync', 'LoadURL']
    assert client.quiet is True
    client.navigate(HOME)
    assert client.quiet is False


def test_ordinary_navigation_runs_nothing_extra():
    client = make_client()
    client.navigate(HOME)
    client.view.RunScriptAsync.assert_not_called()


@pytest.mark.parametrize('action, quiet', [('play', False), ('toggle', False), ('next', False),
                                           ('collect_search_results', True), ('own_profile', True)])
def test_only_asking_for_playback_ends_the_silence(action, quiet):
    client = make_client()
    client.quiet = True
    with patch('ui.webview_client.wx.CallLater'), patch('ui.webview_client.webview_native.evaluate'):
        client.execute(action, None, Mock())
    assert client.quiet is quiet


def list_frame(**data):
    frame = Mock(_active_name='TikTok', _closing_app=False, platform_data={'TikTok': dict(data)},
                 clients={'TikTok': Mock(pending=None)})
    frame.query_field.GetValue.return_value = 'gatos'
    return frame


def test_a_search_stops_the_video_on_screen_and_reads_on_a_hidden_page():
    frame = list_frame()
    MainFrame.search(frame)
    frame.clients['TikTok'].set_active.assert_called_once_with(False)
    frame.clients['TikTok'].navigate.assert_not_called()
    frame._start_search_worker.assert_called_once_with('TikTok', SEARCH)


def test_the_search_on_the_visible_page_opens_it_silent():
    frame = list_frame()
    MainFrame._search_on_page(frame, 'TikTok', SEARCH)
    assert frame.clients['TikTok'].navigate.call_args.kwargs['quiet'] is True


def test_the_liked_list_opens_silent_with_the_focus_on_the_list():
    frame = list_frame()
    MainFrame._show_library_screen(frame, 'TikTok', 'liked', HOME)
    assert frame.open_network.call_args.kwargs['quiet'] is True
    frame._await_library.assert_called_once_with('TikTok', 'liked')
    MainFrame._await_library(frame, 'TikTok', 'liked')
    frame.results_list.SetFocus.assert_called_once_with()
    assert frame.platform_data['TikTok']['player_tab'] == 'liked'


def test_the_list_is_named_after_what_it_shows():
    frame = Mock()
    frame.results_list.GetName.return_value = 'Resultados da pesquisa'
    MainFrame._name_results(frame, 'liked')
    frame.results_list.SetName.assert_called_once_with('Vídeos curtidos')
    frame.search_progress_label.SetLabel.assert_called_once_with('Carregando vídeos curtidos...')
    frame.results_list.SetName.reset_mock()
    MainFrame._name_results(frame)
    frame.results_list.SetName.assert_not_called()


@pytest.mark.parametrize('data, cancelled', [({}, True), ({'results': ('listed',)}, False)])
def test_leaving_gives_up_only_a_list_that_has_not_opened(data, cancelled):
    frame = list_frame(**data)
    MainFrame._stop_unopened_library(frame)
    assert frame._cancel_library.called is cancelled
    frame._set_search_loading.assert_called_once_with(False)


def test_a_new_search_leaves_the_liked_tab():
    frame = list_frame(library='liked', player_tab='liked')
    MainFrame.search(frame)
    assert not {'library', 'player_tab'} & set(frame.platform_data['TikTok'])
