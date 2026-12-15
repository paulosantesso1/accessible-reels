"""The start menu is one more path to actions the shortcuts already reach."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import wx

from ui.app_frame import MainFrame
from ui.shortcuts import DEFAULT_SHORTCUTS
from ui.start_menu import START_MENU_ITEMS, StartMenuMixin, start_menu_hint, start_menu_labels


def test_items_follow_the_order_of_the_platform_shortcuts():
    assert start_menu_labels(()) == [
        'TikTok, não aberto', 'Instagram, não aberto', 'YouTube Shorts, não aberto', 'Kwai, não aberto',
        'Abrir link', 'Configurações', 'Ajuda de atalhos', 'Sair',
    ]


def test_platform_items_tell_the_local_state_without_claiming_login():
    labels = start_menu_labels(('YouTube', 'Kwai'))
    assert labels[:4] == ['TikTok, não aberto', 'Instagram, não aberto', 'YouTube Shorts, aberto', 'Kwai, aberto']
    assert not any('logado' in label.lower() or 'login' in label.lower() for label in labels)


@pytest.mark.parametrize('index, action', [
    (0, 'select_tiktok'), (1, 'select_instagram'), (2, 'select_youtube'), (3, 'select_kwai'),
    (4, 'open_link'), (5, 'open_settings'), (6, 'show_help'), (7, 'exit'),
])
def test_enter_takes_the_same_route_as_the_shortcut(index, action):
    frame = SimpleNamespace(start_menu=Mock(), _invoke_shortcut=Mock())
    frame.start_menu.GetSelection.return_value = index
    StartMenuMixin._activate_start_menu_item(frame)
    frame._invoke_shortcut.assert_called_once_with(action)


def test_enter_on_the_platform_already_on_screen_returns_to_its_video_without_reloading():
    frame = SimpleNamespace(start_menu=Mock(), _invoke_shortcut=Mock(), _return_to_player=Mock(),
                            _active_name='Instagram', current=Mock(return_value=object()))
    frame.start_menu.GetSelection.return_value = 1
    StartMenuMixin._activate_start_menu_item(frame)
    frame._return_to_player.assert_called_once_with()
    frame._invoke_shortcut.assert_not_called()


def test_enter_on_another_open_platform_still_takes_the_shortcut_route():
    frame = SimpleNamespace(start_menu=Mock(), _invoke_shortcut=Mock(), _return_to_player=Mock(),
                            _active_name='Instagram', current=Mock(return_value=object()))
    frame.start_menu.GetSelection.return_value = 0
    StartMenuMixin._activate_start_menu_item(frame)
    frame._invoke_shortcut.assert_called_once_with('select_tiktok')
    frame._return_to_player.assert_not_called()


def test_enter_without_a_selected_item_does_nothing():
    frame = SimpleNamespace(start_menu=Mock(), _invoke_shortcut=Mock())
    frame.start_menu.GetSelection.return_value = wx.NOT_FOUND
    StartMenuMixin._activate_start_menu_item(frame)
    frame._invoke_shortcut.assert_not_called()


def key_event(code, modifiers=False):
    event = Mock()
    event.GetKeyCode.return_value = code
    event.HasAnyModifiers.return_value = modifiers
    return event


@pytest.mark.parametrize('code', [wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER])
def test_enter_key_activates_the_selected_item(code):
    frame = SimpleNamespace(_activate_start_menu_item=Mock())
    event = key_event(code)
    StartMenuMixin._start_menu_key_down(frame, event)
    frame._activate_start_menu_item.assert_called_once_with()
    event.Skip.assert_not_called()


@pytest.mark.parametrize('event', [key_event(wx.WXK_DOWN), key_event(wx.WXK_RETURN, modifiers=True)])
def test_other_keys_keep_their_native_behaviour(event):
    frame = SimpleNamespace(_activate_start_menu_item=Mock())
    StartMenuMixin._start_menu_key_down(frame, event)
    frame._activate_start_menu_item.assert_not_called()
    event.Skip.assert_called_once_with()


def test_refresh_rewrites_only_the_item_whose_state_changed():
    current = start_menu_labels(())
    menu = Mock()
    menu.GetString.side_effect = lambda index: current[index]
    frame = SimpleNamespace(start_menu=menu, views={'Instagram': Mock()})
    StartMenuMixin._refresh_start_menu(frame)
    menu.SetString.assert_called_once_with(1, 'Instagram, aberto')


def test_opening_a_platform_from_the_menu_shows_the_player_and_moves_focus_there():
    frame = SimpleNamespace(activities=Mock(), _focus_player_top=Mock(), start_menu_page=4, interface_hidden=False)
    frame._show_player_page = lambda: MainFrame._show_player_page(frame)
    frame.activities.GetSelection.return_value = 4
    StartMenuMixin._leave_start_menu(frame)
    frame.activities.SetSelection.assert_called_once_with(0)
    frame._focus_player_top.assert_called_once_with()


@pytest.mark.parametrize('page', [0, 1, 2, 3])
def test_opening_a_platform_from_another_screen_keeps_that_screen_and_its_focus(page):
    frame = SimpleNamespace(activities=Mock(), _focus_player_top=Mock(), start_menu_page=4)
    frame.activities.GetSelection.return_value = page
    StartMenuMixin._leave_start_menu(frame)
    frame.activities.SetSelection.assert_not_called()
    frame._focus_player_top.assert_not_called()


def test_hint_names_the_keys_in_use_not_fixed_ones():
    assert start_menu_hint() == ('Use as setas para escolher e Enter para acionar. '
                                 'F1 mostra os atalhos; F2 abre as Configurações.')
    remapped = dict(DEFAULT_SHORTCUTS, show_help='F9')
    assert 'F9 mostra os atalhos' in start_menu_hint(remapped)


@pytest.mark.parametrize('code', [wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER])
def test_enter_reaches_the_menu_through_the_window_key_hook(code):
    frame = Mock(start_menu_page=4)
    frame.activities.GetSelection.return_value = 4
    event = key_event(code)
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=frame.start_menu):
        MainFrame._plain_shortcuts(frame, event)
    frame._activate_start_menu_item.assert_called_once_with()
    event.Skip.assert_not_called()


def test_tab_handler_knows_the_start_menu_page():
    frame = Mock(start_menu_page=4)
    frame.activities.GetSelection.return_value = 4
    event = key_event(wx.WXK_TAB)
    event.ControlDown.return_value = event.AltDown.return_value = event.ShiftDown.return_value = False
    event.GetEventObject.return_value = frame.start_menu
    MainFrame._keep_tab_in_app(frame, event)
    frame.start_menu.SetFocus.assert_called_once_with()


@pytest.mark.parametrize('page', [0, 2])
def test_escape_without_an_open_platform_returns_to_the_start_menu(page):
    frame = Mock(start_menu_page=4)
    frame.activities.GetSelection.return_value = page
    frame.current.return_value = None
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=frame.query_field):
        MainFrame._plain_shortcuts(frame, key_event(wx.WXK_ESCAPE))
    frame._show_start_menu.assert_called_once_with()
    frame.home.assert_not_called()
    frame.status.assert_not_called()
    assert frame._set_search_loading.called == (page == 2)


def test_escape_with_an_open_platform_keeps_todays_behaviour():
    frame = Mock(start_menu_page=4)
    frame.activities.GetSelection.return_value = 2
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=frame.query_field):
        MainFrame._plain_shortcuts(frame, key_event(wx.WXK_ESCAPE))
    frame.home.assert_called_once_with()
    frame._show_start_menu.assert_not_called()


def test_showing_the_start_menu_focuses_the_list_without_touching_the_selection():
    frame = SimpleNamespace(activities=Mock(), start_menu=Mock(), start_menu_page=4)
    StartMenuMixin._show_start_menu(frame)
    frame.activities.SetSelection.assert_called_once_with(4)
    frame.start_menu.SetFocus.assert_called_once_with()
    frame.start_menu.SetSelection.assert_not_called()


def test_open_selected_platform_on_the_start_menu_opens_the_highlighted_item():
    frame = Mock()
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=frame.start_menu):
        MainFrame._invoke_shortcut(frame, 'open_selected_platform')
    frame._activate_start_menu_item.assert_called_once_with()
    frame.open_network.assert_not_called()


def test_open_selected_platform_elsewhere_keeps_todays_behaviour():
    frame = Mock()
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=frame.details_field):
        MainFrame._invoke_shortcut(frame, 'open_selected_platform')
    frame.open_network.assert_called_once_with()
    frame._activate_start_menu_item.assert_not_called()


def test_escape_on_the_start_menu_does_not_jump_to_an_empty_player():
    frame = Mock(start_menu_page=4)
    frame.activities.GetSelection.return_value = 4
    frame.current.return_value = None
    event = key_event(wx.WXK_ESCAPE)
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=frame.start_menu):
        MainFrame._plain_shortcuts(frame, event)
    frame.focus_controls.assert_not_called()


class Host(StartMenuMixin, wx.Frame):
    """The smallest real window the mixin can be built on."""

    def __init__(self):
        super().__init__(None)
        self.views = {}
        self.activities = wx.Simplebook(self)
        self.activities.AddPage(wx.Panel(self.activities), 'Player')
        self._invoke_shortcut = Mock()
        self._build_start_menu()


@pytest.fixture
def host():
    app = wx.App(clearSigInt=False)
    frame = Host()
    yield frame
    frame.Destroy()
    app.Destroy()


def test_real_list_is_named_and_holds_the_eight_items(host):
    assert isinstance(host.start_menu, wx.ListBox)
    assert host.start_menu.GetName() == 'Menu inicial'
    assert host.start_menu.GetStrings() == start_menu_labels(())
    assert host.start_menu.GetSelection() == 0
    assert host.activities.GetPage(host.start_menu_page) is host.start_menu.GetParent()
    assert len(START_MENU_ITEMS) == 8


def test_real_list_keeps_the_selection_when_a_state_changes(host):
    host.start_menu.SetSelection(2)
    host.views['TikTok'] = object()
    host._refresh_start_menu()
    assert host.start_menu.GetString(0) == 'TikTok, aberto'
    assert host.start_menu.GetSelection() == 2


def test_real_double_click_activates_like_enter(host):
    host.start_menu.SetSelection(6)
    event = wx.CommandEvent(wx.wxEVT_LISTBOX_DCLICK, host.start_menu.GetId())
    event.SetEventObject(host.start_menu)
    host.start_menu.GetEventHandler().ProcessEvent(event)
    host._invoke_shortcut.assert_called_once_with('show_help')
