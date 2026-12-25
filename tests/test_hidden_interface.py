"""Hidden interface stays the choice: every video plays behind the empty page."""
import json
from unittest.mock import Mock, patch

import pytest
import wx

from ui.app_frame import MainFrame
from ui.settings_dialog import SettingsDialog

PLAYER, SEARCH, HIDDEN = 0, 2, 5


def frame(hidden=True, page=PLAYER, **data):
    host = Mock(interface_hidden=hidden, hidden_page=HIDDEN, _active_name='TikTok',
                _interface_return_page=PLAYER, platform_data={'TikTok': dict(data)},
                shortcuts={'toggle_interface': 'Alt+O'})
    host.activities.GetSelection.return_value = page
    host._show_player_page.side_effect = lambda: MainFrame._show_player_page(host)
    return host


@pytest.fixture(autouse=True)
def saved():
    """Never touch the real settings of whoever runs the tests."""
    with patch('ui.player_panel.save_download_settings') as save:
        yield save


def test_hiding_is_saved_and_showing_again_too(saved):
    host = frame(hidden=False)
    with patch('ui.player_panel.wx.Window.FindFocus'):
        MainFrame.toggle_interface(host)
    host._keep_interface_hidden.assert_called_once_with(True)
    MainFrame._keep_interface_hidden(host, True)
    saved.assert_called_once_with({'interface_hidden': True})
    assert host.interface_hidden is True


def test_a_video_opened_from_the_results_stays_hidden():
    host = frame(page=SEARCH, results=('video',))
    host._results = (Mock(url='https://www.tiktok.com/@a/video/1'),)
    host._live_chat_open = False
    host.results_list.GetSelection.return_value = 0
    host.clients = {'TikTok': Mock(pending=None)}
    MainFrame.open_result(host)
    host.focus_controls.assert_called_once_with()
    MainFrame.focus_controls(host)
    host.activities.SetSelection.assert_called_once_with(HIDDEN)
    host.hidden_page_panel.SetFocus.assert_called_once_with()
    host.player_focus_target.SetFocus.assert_not_called()
    assert host._interface_return_page == PLAYER


def test_without_the_choice_the_player_comes_back():
    host = frame(hidden=False)
    assert MainFrame._show_player_page(host) is True
    host.activities.SetSelection.assert_called_once_with(PLAYER)
    host.hidden_page_panel.SetFocus.assert_not_called()


def test_a_platform_opened_from_the_start_menu_stays_hidden():
    host = frame(page=4)
    host.start_menu_page = 4
    MainFrame._leave_start_menu(host)
    host.activities.SetSelection.assert_called_once_with(HIDDEN)
    host._focus_player_top.assert_not_called()


@pytest.mark.parametrize('data, back', [({'is_list_mode': True, 'results': ('video',)}, True),
                                        ({'is_list_mode': False}, False)])
def test_esc_behind_the_hidden_interface_goes_back_to_the_list(data, back):
    host = frame(page=HIDDEN, **data)
    MainFrame._leave_hidden_list_video(host)
    assert host.return_to_results.called is back


@pytest.mark.parametrize('hidden, page, hides, shows', [(True, PLAYER, True, False), (False, HIDDEN, False, True),
                                                        (True, SEARCH, False, False)])
def test_the_settings_apply_at_once_to_the_player(hidden, page, hides, shows):
    host = frame(hidden=hidden, page=page)
    MainFrame._apply_interface_setting(host)
    assert (host.activities.SetSelection.call_args == ((HIDDEN,),)) is hides
    assert host.toggle_interface.called is shows


@pytest.mark.parametrize('stored, expected', [({}, False), ({'interface_hidden': True}, True),
                                              ({'interface_hidden': 'sim'}, False)])
def test_the_choice_is_read_when_the_app_opens(stored, expected):
    host = Mock()
    with patch('video_download.load_download_settings', return_value=stored):
        MainFrame._load_window_settings(host)
    assert host.interface_hidden is expected


def test_the_settings_window_shows_and_saves_the_choice(tmp_path):
    settings = tmp_path / 'download-settings.json'
    settings.write_text(json.dumps({'interface_hidden': True}), encoding='utf-8')
    app = wx.App(clearSigInt=False)
    with patch('ui.settings_dialog.settings_path', return_value=settings), \
            patch('ui.settings_dialog.set_preferred_browser'):
        dialog = SettingsDialog(None)
        try:
            assert dialog.cb_interface_hidden.GetValue() is True
            dialog.cb_interface_hidden.SetValue(False)
            with patch.object(dialog, 'EndModal'):
                dialog.on_save(None)
        finally:
            dialog.Destroy()
    app.Destroy()
    assert json.loads(settings.read_text(encoding='utf-8'))['interface_hidden'] is False


def test_the_feed_opened_from_the_start_menu_stays_hidden():
    """The app reopens on the start menu; the feed chosen there follows the saved choice."""
    from ui.start_menu import StartMenuMixin
    host = frame(page=4)
    host.start_menu_page = 4
    StartMenuMixin._leave_start_menu(host)
    host.activities.SetSelection.assert_called_once_with(HIDDEN)
    host.hidden_page_panel.SetFocus.assert_called_once_with()
    host._focus_player_top.assert_not_called()


def test_the_start_menu_shortcut_leaves_the_hidden_interface_and_keeps_the_choice(saved):
    host = frame(page=HIDDEN)
    MainFrame._invoke_shortcut(host, 'back_to_start_menu')
    host.back_to_start_menu.assert_called_once_with()
    MainFrame.back_to_start_menu(host)
    host._close_platforms.assert_called_once_with()
    host._show_start_menu.assert_called_once_with()
    saved.assert_not_called()
    assert host.interface_hidden is True


def closable(**data):
    """A frame with TikTok open: its page, its client and what the app knows of it."""
    host = Mock(_browser_download=None, _live_chat_open=False)
    view, client = Mock(), Mock(pending=None)
    host.views, host.clients, host.platform_data = {'TikTok': view}, {'TikTok': client}, {'TikTok': dict(data)}
    return host, view, client


def test_closing_leaves_no_platform_open():
    host, view, client = closable()
    assert MainFrame._close_platforms(host) is True
    client.close.assert_called_once_with()
    host.content.Detach.assert_called_once_with(view)
    view.Destroy.assert_called_once_with()
    assert host.views == host.clients == host.platform_data == {}
    host._cancel_library.assert_called_once_with()
    host._refresh_session_controls.assert_called_once_with()
    assert host.auto_scroll_enabled is False


def test_closing_stops_the_follow_check_of_the_page_too():
    worker = Mock()
    host, _view, _client = closable(follow_verification={'worker': worker})
    MainFrame._close_platforms(host)
    worker.close.assert_called_once_with()


def test_a_download_reading_from_the_page_keeps_it_open():
    host, view, client = closable()
    host._browser_download = Mock(done=False)
    assert MainFrame._close_platforms(host) is False
    client.close.assert_not_called()
    view.Destroy.assert_not_called()
    host.status.assert_called_once_with('Aguarde o download terminar.')


@pytest.mark.parametrize('action, message', [
    ('download_link', 'Aguarde o aplicativo identificar o vídeo do download.'),
    ('post_comment', 'Aguarde a confirmação do comentário antes de voltar ao menu inicial.'),
])
def test_an_answer_still_awaited_keeps_the_page_open(action, message):
    host, view, client = closable()
    client.pending = {'action': action}
    assert MainFrame._close_platforms(host) is False
    client.close.assert_not_called()
    view.Destroy.assert_not_called()
    host._cancel_library.assert_not_called()
    host.status.assert_called_once_with(message)


def test_an_ordinary_command_does_not_keep_the_page_open():
    host, _view, client = closable()
    client.pending = {'action': 'info'}
    assert MainFrame._close_platforms(host) is True
    client.close.assert_called_once_with()


@pytest.mark.parametrize('hidden, expected', [
    (True, 'Interface oculta: Alt+O mostra os controles; F6 entra na página.'),
    (False, 'Use os controles ou F6 para acessar a página.'),
])
def test_opening_a_platform_says_how_to_reach_the_video(hidden, expected):
    host = frame(hidden=hidden)
    host._hidden_interface_hint.side_effect = lambda: MainFrame._hidden_interface_hint(host)
    assert MainFrame._player_hint(host, 'Use os controles ou F6 para acessar a página.') == expected
