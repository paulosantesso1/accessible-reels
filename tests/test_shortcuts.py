from __future__ import annotations

import json

import wx

from ui.player_panel import PlayerPanelMixin
from ui.search_panel import SearchPanelMixin
import pytest
from unittest.mock import Mock, patch
from pathlib import Path

from ui.app_frame import (
    MainFrame,
    comment_details_text,
    comment_list_label,
    keyboard_help_text,
    webview_browser_arguments,
)
from ui.shortcuts import (ACCELERATOR_SPECS, DEFAULT_SHORTCUTS,
                          SEEK_ACCELERATOR_SPECS, load_shortcut_settings,
                          moved_shortcuts, save_shortcut_settings, shortcut_to_windows)


class AcceleratorHarness:
    _configure_accelerators = MainFrame._configure_accelerators

    def __init__(self):
        self._accelerator_ids = {}
        self.handlers = {}
        self.actions = []
        self.page_focuses = 0
        self.control_focuses = 0
        self.opened_platforms = []
        self._configure_accelerators()

    def Bind(self, _event_type, handler, *, id):
        self.handlers[id] = handler

    def SetAcceleratorTable(self, table):
        self.table = table

    def dispatch(self, action):
        self.actions.append(action)

    def toggle_page_controls(self, _event=None):
        self.page_focuses += 1

    def _select_platform(self, _name):
        pass

    def _open_platform(self, name):
        self.opened_platforms.append(name)

    def open_network(self):
        pass

    def open_link(self):
        pass

    def trigger(self, action):
        self.handlers[self._accelerator_ids[action]](object())


def test_required_accelerators_are_preserved():
    shortcuts = {action: (modifiers, key) for action, modifiers, key in ACCELERATOR_SPECS}
    assert shortcuts["toggle_playback"] == (wx.ACCEL_ALT, ord("P"))
    assert shortcuts["next_video"] == (wx.ACCEL_ALT, wx.WXK_DOWN)
    assert shortcuts["previous_video"] == (wx.ACCEL_ALT, wx.WXK_UP)
    assert shortcuts["volume_up"] == (wx.ACCEL_ALT | wx.ACCEL_SHIFT, wx.WXK_UP)
    assert shortcuts["volume_down"] == (wx.ACCEL_ALT | wx.ACCEL_SHIFT, wx.WXK_DOWN)
    assert shortcuts["speed_down"] == (wx.ACCEL_SHIFT, ord(","))
    assert shortcuts["speed_up"] == (wx.ACCEL_SHIFT, ord("."))
    assert shortcuts["open_comments"] == (wx.ACCEL_ALT | wx.ACCEL_SHIFT, ord("C"))
    assert shortcuts["toggle_like"] == (wx.ACCEL_ALT, ord("L"))
    assert shortcuts["toggle_favorite"] == (wx.ACCEL_ALT, ord("F"))
    assert shortcuts["read_follow_status"] == (wx.ACCEL_ALT, ord("G"))
    assert shortcuts["open_profile"] == (wx.ACCEL_ALT | wx.ACCEL_SHIFT, ord("P"))
    assert shortcuts["not_interested"] == (wx.ACCEL_ALT | wx.ACCEL_SHIFT, ord("N"))


def test_shortcut_preferences_are_saved_together(tmp_path):
    path = tmp_path / "shortcuts.json"
    values = dict(DEFAULT_SHORTCUTS)
    values["toggle_playback"] = "Ctrl+Alt+P"
    save_shortcut_settings(values, {"toggle_playback"}, path)
    loaded, globals_ = load_shortcut_settings(path)
    assert loaded["toggle_playback"] == "Ctrl+Alt+P"
    assert globals_ == {"toggle_playback"}


def test_duplicate_shortcuts_are_rejected(tmp_path):
    values = dict(DEFAULT_SHORTCUTS)
    values["toggle_playback"] = values["copy_link"]
    with pytest.raises(ValueError, match="mesmo atalho") as error:
        save_shortcut_settings(values, set(), tmp_path / "shortcuts.json")
    assert 'Alt+C está em "Reproduzir ou pausar" e em "Copiar link"' in str(error.value)


def settings_before_the_start_menu(path, **custom):
    """What 1.3.2 saved: every command it had, none of the new ones."""
    new = {'toggle_interface', 'back_to_start_menu', 'focus_first', 'focus_last'}
    values = {action: key for action, key in DEFAULT_SHORTCUTS.items() if action not in new}
    values.update(home='Ctrl+Home', open_selected_platform='Ctrl+Enter', **custom)
    path.write_text(json.dumps({'shortcuts': values, 'global': [], 'configured': []}), encoding='utf-8')


def test_new_commands_keep_their_defaults_when_nobody_uses_them(tmp_path):
    path = tmp_path / 'shortcuts.json'
    settings_before_the_start_menu(path, copy_link='Ctrl+Alt+C')
    assert load_shortcut_settings(path)[0] == {**DEFAULT_SHORTCUTS, 'copy_link': 'Ctrl+Alt+C'}
    assert moved_shortcuts(path) == []


def test_a_new_command_gives_way_to_the_key_the_person_chose(tmp_path):
    path = tmp_path / 'shortcuts.json'
    settings_before_the_start_menu(path, copy_link='Alt+M', read_author='Ctrl+End')
    shortcuts, globals_ = load_shortcut_settings(path)
    assert (shortcuts['copy_link'], shortcuts['read_author']) == ('Alt+M', 'Ctrl+End')
    # Alt+Shift+M already mutes, so the next closest key is taken.
    assert (shortcuts['back_to_start_menu'], shortcuts['focus_last']) == ('Ctrl+Shift+M', 'Alt+Shift+End')
    assert len(set(shortcuts.values())) == len(shortcuts)
    assert moved_shortcuts(path) == [('Voltar ao menu inicial', 'Ctrl+Shift+M'),
                                     ('Ir para o final da interface', 'Alt+Shift+End')]
    save_shortcut_settings(shortcuts, globals_, path)
    assert load_shortcut_settings(path)[0] == shortcuts
    assert moved_shortcuts(path) == []


def test_the_moved_keys_are_told_once(tmp_path):
    path = tmp_path / 'shortcuts.json'
    settings_before_the_start_menu(path, copy_link='Alt+M')
    with patch('ui.shortcuts.settings_path', return_value=path), \
            patch('ui.app_frame.wx.MessageBox') as message:
        MainFrame._tell_moved_shortcuts(Mock())
        MainFrame._tell_moved_shortcuts(Mock())
    message.assert_called_once()
    assert 'Voltar ao menu inicial: Ctrl+Shift+M' in message.call_args.args[0]


def test_windows_global_hotkey_conversion_uses_virtual_keys():
    modifiers, key = shortcut_to_windows("Alt+Shift+Left")
    assert modifiers & 0x0001 and modifiers & 0x0004 and modifiers & 0x4000
    assert key == 0x25


def test_webview_arguments_keep_background_commands_and_existing_options():
    arguments = webview_browser_arguments('--existing-option=value')
    assert '--existing-option=value' in arguments
    assert '--disable-backgrounding-occluded-windows' in arguments
    assert '--disable-renderer-backgrounding' in arguments
    assert '--disable-background-timer-throttling' in arguments


def test_global_registration_survives_window_activation_changes():
    frame = type('Frame', (), {})()
    frame.global_shortcuts = {'next_video'}
    frame.shortcuts = dict(DEFAULT_SHORTCUTS)
    frame._registered_hotkeys = set()
    frame._registered_hotkey_actions = set()
    frame._system_hotkey_ids = {}
    frame.RegisterHotKey = Mock(return_value=True)
    frame.UnregisterHotKey = Mock()
    frame.status = Mock()

    MainFrame._sync_system_hotkeys(frame, False)
    MainFrame._sync_system_hotkeys(frame, True)
    MainFrame._sync_system_hotkeys(frame, False)

    # Alt+Down is registered once and remains registered while the frame loses
    # focus; only the local F6 registration is removed.
    next_id = frame._system_hotkey_ids['next_video']
    assert sum(call.args[0] == next_id for call in frame.RegisterHotKey.call_args_list) == 1
    assert frame.UnregisterHotKey.call_args.args[0] != next_id


def test_accelerators_dispatch_the_current_window_actions():
    harness = AcceleratorHarness()
    for action in ("toggle_playback", "next_video", "previous_video", "copy_link", "volume_up", "speed_up", "open_profile"):
        harness.trigger(action)
    assert harness.actions == ["toggle_playback", "next_video", "previous_video", "copy_link", "volume_up", "speed_up", "open_profile"]


def test_seek_accelerators_dispatch_their_actions():
    harness = AcceleratorHarness()
    harness.trigger("seek_back_15")
    harness.trigger("seek_forward_30")
    assert harness.actions == ["seek_back_15", "seek_forward_30"]


def test_f6_shortcut_toggles_between_page_and_controls():
    harness = AcceleratorHarness()
    harness.handlers[harness._accelerator_ids['toggle_page_controls']](object())
    assert harness.page_focuses == 1


def test_tab_cycle_stays_within_the_active_app_controls():
    detail, comments, comment_details = Mock(), Mock(), Mock()
    frame = type('Frame', (), {})()
    frame.details_field = detail
    frame.comments_list = comments
    frame.comment_details_field = comment_details
    frame.query_field = Mock()
    frame.results_list = Mock()
    frame.activities = Mock()
    frame.activities.GetSelection.return_value = 1
    frame._comment_focus_controls = lambda: MainFrame._comment_focus_controls(frame)
    frame._cycle_comment_focus = lambda source, backwards=False: MainFrame._cycle_comment_focus(frame, source, backwards)
    event = Mock()
    event.GetKeyCode.return_value = wx.WXK_TAB
    event.ControlDown.return_value = False
    event.AltDown.return_value = False
    event.ShiftDown.return_value = False
    event.GetEventObject.return_value = comments
    MainFrame._keep_tab_in_app(frame, event)
    comment_details.SetFocus.assert_called_once()
    event.Skip.assert_not_called()


def test_global_tab_hook_keeps_comment_navigation_out_of_the_webview():
    frame = type('Frame', (), {})()
    frame.activities = Mock()
    frame.activities.GetSelection.return_value = 1
    frame.focus_controls = Mock()
    frame._cycle_comment_focus = Mock()
    # The real Player handler: it must leave keys of the other screens alone.
    frame._player_actions = {}
    frame._player_key = lambda event, focused: PlayerPanelMixin._player_key(frame, event, focused)
    frame._search_key = lambda event, focused: SearchPanelMixin._search_key(frame, event, focused)
    event = Mock()
    event.GetKeyCode.return_value = wx.WXK_TAB
    event.ControlDown.return_value = False
    event.AltDown.return_value = False
    event.ShiftDown.return_value = False
    webview = Mock()
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=webview):
        MainFrame._plain_shortcuts(frame, event)
    frame._cycle_comment_focus.assert_called_once_with(webview, False)
    event.Skip.assert_not_called()


def test_f1_help_lists_focus_and_player_shortcuts():
    help_text = keyboard_help_text()
    assert 'Shift+< — Diminuir velocidade' in help_text
    assert 'Shift+> — Aumentar velocidade' in help_text
    assert 'Alt+S — Sair' in help_text
    assert 'F6 — Alternar entre aplicativo e página' in help_text
    assert 'Alt+P — Reproduzir ou pausar' in help_text
    assert 'Ctrl+1 — Abrir ou mostrar TikTok; de novo, recarrega o feed' in help_text
    assert 'sem rede aberta, voltar ao menu inicial' in help_text
    assert 'Ctrl+Enter' not in help_text
    assert 'Os atalhos de uma letra' not in help_text


def test_ctrl_number_shortcuts_open_the_requested_platform():
    harness = AcceleratorHarness()
    harness.handlers[harness._accelerator_ids['select_tiktok']](object())
    harness.handlers[harness._accelerator_ids['select_instagram']](object())
    harness.handlers[harness._accelerator_ids['select_youtube']](object())
    assert harness.opened_platforms == ['TikTok', 'Instagram', 'YouTube']


def test_comments_use_a_short_list_label_and_full_read_only_details():
    text = 'Um comentário bem longo ' * 8
    label = comment_list_label(2, 3, text)
    assert label.startswith('Comentário 2 de 3:')
    assert label.endswith('...')
    assert comment_details_text(2, 3, text) == f'Comentário 2 de 3\n\n{text.strip()}'



@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_platform_menu_action_selects_and_opens_the_requested_platform(platform):
    frame = type('Frame', (), {})()
    frame._tiktok_follow_verification_active = Mock(return_value=False)
    frame._active_name = 'TikTok' if platform != 'TikTok' else 'Instagram'
    frame.current = Mock(return_value=False)
    frame.platform_data = {platform: {}}
    frame.clients = {platform: Mock()}
    frame._select_platform = Mock()
    frame.network = Mock()
    frame.network.GetStringSelection.return_value = platform
    frame.open_network = Mock()
    MainFrame._open_platform(frame, platform)
    frame._select_platform.assert_called_once_with(platform)
    frame.open_network.assert_called_once_with()


@pytest.mark.parametrize('screen, on_tabs, focus_moves', [
    (0, False, False),  # the Player
    (1, False, True),   # the comments
    (2, False, True),   # a list or the search
    (2, True, False),   # the tabs above a list
])
def test_the_shortcut_of_the_open_platform_leaves_the_list_for_the_feed(screen, on_tabs, focus_moves):
    client = Mock()
    frame = Mock(_active_name='TikTok', _live_chat_open=False, clients={'TikTok': client},
                 platform_data={'TikTok': {'is_list_mode': True, 'player_tab': 'liked'}})
    frame.network.GetStringSelection.return_value = 'TikTok'
    frame.activities.GetSelection.return_value = screen
    frame.player_tabs.HasFocus.return_value = on_tabs
    frame.home = lambda **options: MainFrame.home(frame, **options)
    MainFrame._open_platform(frame, 'TikTok')
    client.set_active.assert_called_once_with(True)
    client.navigate.assert_called_once_with('https://www.tiktok.com/foryou')
    assert frame.platform_data['TikTok'] == {'is_list_mode': False}
    assert frame.focus_controls.called is focus_moves
    assert frame._show_player_page.called is not focus_moves
    said = frame.status if focus_moves else frame._tab_news
    said.assert_called_once_with('Voltando ao feed do TikTok...')


def test_webview2_recovery_reports_reinstall_when_backend_fails():
    frame = Mock()
    with patch('ui.app_frame.html2.WebView.IsBackendAvailable', return_value=False), \
            patch('ui.app_frame.wx.MessageBox') as message:
        MainFrame.install_webview2_runtime(frame)
    assert 'Reinstale o Accessible Reels' in message.call_args.args[0]


def test_settings_result_refreshes_the_download_folder():
    frame = Mock(_download_folder=None)
    dialog = Mock()
    dialog.ShowModal.return_value = wx.ID_OK
    with patch('ui.settings_dialog.SettingsDialog', return_value=dialog), \
            patch('video_download.load_download_folder', return_value=Path('D:/Videos')):
        MainFrame.dispatch(frame, 'open_settings')

    assert frame._download_folder == Path('D:/Videos')
    dialog.Destroy.assert_called_once()


MEDIA_GLOBALS = {'media_next', 'media_previous', 'media_play_pause'}


def test_media_keys_are_global_by_default_and_registered_without_modifiers(tmp_path):
    from ui.shortcuts import can_be_global, display_shortcut

    shortcuts, globals_ = load_shortcut_settings(tmp_path / 'missing.json')
    assert globals_ == MEDIA_GLOBALS
    assert all(can_be_global(shortcuts[action]) for action in MEDIA_GLOBALS)
    codes = {action: shortcut_to_windows(shortcuts[action]) for action in MEDIA_GLOBALS}
    # No modifiers (only MOD_NOREPEAT) and the Windows virtual keys for next, previous, play/pause.
    assert codes == {'media_next': (0x4000, 0xB0), 'media_previous': (0x4000, 0xB1),
                     'media_play_pause': (0x4000, 0xB3)}
    assert display_shortcut(shortcuts['media_next']) == 'Próxima faixa'


def test_settings_saved_before_media_keys_existed_get_them_switched_on(tmp_path):
    path = tmp_path / 'shortcuts.json'
    path.write_text('{"shortcuts": {}, "global": ["next_video"]}', encoding='utf-8')
    assert load_shortcut_settings(path)[1] == {'next_video'} | MEDIA_GLOBALS


def test_media_keys_switched_off_by_the_user_stay_off(tmp_path):
    path = tmp_path / 'shortcuts.json'
    save_shortcut_settings(dict(DEFAULT_SHORTCUTS), {'next_video'}, path)
    assert load_shortcut_settings(path)[1] == {'next_video'}


def test_media_keys_control_the_videos():
    frame = type('Frame', (), {})()
    frame.dispatch = Mock()
    for key, action in (('media_next', 'next_video'), ('media_previous', 'previous_video'),
                        ('media_play_pause', 'toggle_playback')):
        MainFrame._invoke_shortcut(frame, key)
        frame.dispatch.assert_called_with(action)


def test_media_key_accelerators_are_accepted_by_wx():
    keys = {action: (modifiers, key) for action, modifiers, key in ACCELERATOR_SPECS}
    assert keys['media_next'] == (wx.ACCEL_NORMAL, wx.WXK_MEDIA_NEXT_TRACK)
    wx.AcceleratorTable([(modifiers, key, wx.NewIdRef()) for modifiers, key in keys.values()])


def test_webview_stops_handling_media_keys_and_keeps_other_disabled_features():
    assert webview_browser_arguments('').endswith(
        '--disable-features=HardwareMediaKeyHandling,CalculateNativeWinOcclusion')
    merged = webview_browser_arguments('--other --disable-features=Foo,Bar').split()
    assert '--disable-features=Foo,Bar,HardwareMediaKeyHandling,CalculateNativeWinOcclusion' in merged
    assert sum(value.startswith('--disable-features=') for value in merged) == 1
    assert webview_browser_arguments(webview_browser_arguments('')) == webview_browser_arguments('')


def test_webview_disables_native_window_occlusion():
    # On Windows, Chromium separately tracks whether the host window is
    # fully covered by another native window and, when it is, treats the
    # page as a background tab regardless of the other background flags:
    # rendering stops and script is throttled. That let next/previous
    # (which needs the page to actually render to confirm the feed
    # advanced) time out, and the active video visibly freeze, whenever the
    # window was minimized or covered.
    assert 'CalculateNativeWinOcclusion' in webview_browser_arguments('')


def test_audio_download_has_its_own_shortcut_and_command():
    keys = {action: (modifiers, key) for action, modifiers, key in ACCELERATOR_SPECS}
    assert keys['download_audio'] == (wx.ACCEL_CTRL | wx.ACCEL_SHIFT, ord('B'))
    assert keys['download_audio'] != keys['download_video']
    frame = type('Frame', (), {})()
    frame.start_audio_download = Mock()
    MainFrame._invoke_shortcut(frame, 'download_audio')
    frame.start_audio_download.assert_called_once_with()


def test_ctrl_home_and_end_go_to_the_edges_of_the_interface():
    from ui.shortcuts import DEFAULT_SHORTCUTS, shortcut_to_windows, shortcut_to_wx
    assert (DEFAULT_SHORTCUTS['focus_first'], DEFAULT_SHORTCUTS['focus_last']) == ('Ctrl+Home', 'Ctrl+End')
    # The feed is reached by the platform's own key again, so it has none of its own.
    assert 'home' not in DEFAULT_SHORTCUTS
    assert shortcut_to_wx('Ctrl+End') == (wx.ACCEL_CTRL, wx.WXK_END)
    assert shortcut_to_windows('Ctrl+End')[1] == 0x23
