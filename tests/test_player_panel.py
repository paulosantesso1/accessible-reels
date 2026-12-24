"""The Player's controls are one more path to actions the shortcuts already run."""
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import wx

from ui.app_frame import MainFrame
from ui.player_panel import (LOADING_TEXT, PlayerPanelMixin, action_menu_items, apply_player_result, author_text,
                             description_text, progress_text, toggle_label, volume_text)


def test_button_names_follow_the_confirmed_state():
    assert toggle_label('paused', False) == 'Pausar'
    assert toggle_label('paused', True) == 'Reproduzir'
    assert toggle_label('liked', False) == 'Curtir'
    assert toggle_label('liked', True) == 'Descurtir'
    assert toggle_label('favorited', False) == 'Salvar'
    assert toggle_label('favorited', True) == 'Remover dos salvos'


@pytest.mark.parametrize('unknown', [None, 'yes', 1])
def test_button_names_claim_nothing_while_the_state_is_unknown(unknown):
    assert toggle_label('paused', unknown) == 'Pausar ou reproduzir'
    assert toggle_label('liked', unknown) == 'Curtir ou descurtir'
    assert toggle_label('favorited', unknown) == 'Salvar ou remover dos salvos'


def test_description_and_author_fit_one_line_and_keep_todays_fallbacks():
    assert description_text('  Um Reel\n\nacessível.  ') == 'Um Reel acessível.'
    assert description_text('') == 'Sem descrição disponível.'
    assert author_text(None) == 'Não identificado'
    assert author_text('@ana') == '@ana'


@pytest.mark.parametrize('position, duration, expected', [
    (12, 45, '12 segundos de 45 segundos'),
    (0, 45, '0 segundos de 45 segundos'),
    (61, 130.4, '1 minuto e 1 segundo de 2 minutos e 10 segundos'),
    (120, 120, '2 minutos de 2 minutos'),
    (12, None, '12 segundos'),
    (None, 45, ''),
])
def test_progress_is_told_in_words(position, duration, expected):
    assert progress_text(position, duration) == expected


@pytest.mark.parametrize('text, expected', [
    # December 2026: TikTok's feed showed an author as '@' and a row of U+FFF4.
    ('@\ufff4 \ufff4 \ufff4:\ufff4', 'Não identificado'),
    ('@ana\u200b', '@ana'),
])
def test_author_without_readable_characters_is_not_left_blank(text, expected):
    assert author_text(text) == expected


@pytest.mark.parametrize('text, expected', [
    ('linha um\nlinha dois', 'linha um linha dois'),
    ('😂😂', '😂😂'),
    ('👨\u200d👩\u200d👧 família', '👨\u200d👩\u200d👧 família'),
    ('\ufff4 \u200b', 'Sem descrição disponível.'),
])
def test_description_keeps_what_can_be_read(text, expected):
    assert description_text(text) == expected


def test_volume_is_told_as_a_percentage_or_as_unknown():
    assert volume_text(35) == '35%'
    assert volume_text(None) == ''


def test_like_is_recorded_only_when_the_page_confirms_it():
    data = {'link': 'a'}
    apply_player_result(data, 'toggle_like', {'ok': True})
    assert 'liked' not in data
    apply_player_result(data, 'toggle_like', {'ok': True, 'state': True})
    assert data['liked'] is True
    apply_player_result(data, 'toggle_favorite', {'ok': True, 'state': False})
    assert data['favorited'] is False and data['liked'] is True


def test_another_video_forgets_what_was_confirmed_but_keeps_the_volume():
    data = {'link': 'a'}
    apply_player_result(data, 'toggle_like', {'ok': True, 'state': True})
    apply_player_result(data, 'toggle_playback', {'ok': True, 'paused': True})
    apply_player_result(data, 'volume_up', {'ok': True, 'volume': 0.55})
    data['link'] = 'b'
    apply_player_result(data, 'refresh_info', {'ok': True, 'link': 'b'})
    assert 'liked' not in data and 'paused' not in data
    assert data['volume'] == 55


@pytest.mark.parametrize('action', ['next_video', 'previous_video'])
def test_changing_video_forgets_the_state_even_without_a_link(action):
    data = {'liked': True, 'paused': False, 'position': 9, 'duration': 30}
    apply_player_result(data, action, {'ok': True})
    assert not {'liked', 'paused', 'position', 'duration'} & set(data)


def test_seek_and_position_feed_the_progress():
    data = {'link': 'a', 'player_link': 'a'}
    apply_player_result(data, 'position', {'ok': True, 'position': 12, 'duration': 45, 'paused': False, 'volume': 0.4})
    assert (data['position'], data['duration'], data['paused'], data['volume']) == (12, 45, False, 40)
    apply_player_result(data, 'seek_forward_15', {'ok': True, 'position': 27})
    assert data['position'] == 27 and data['duration'] == 45
    apply_player_result(data, 'position', {'ok': True, 'position': 3, 'duration': None})
    assert data['duration'] is None


def test_details_arriving_end_the_loading_text():
    data = {'player_loading': True}
    apply_player_result(data, 'play', {'ok': True, 'paused': False})
    assert data['player_loading'] is True
    apply_player_result(data, 'refresh_info', {'ok': True, 'author': '@ana'})
    assert 'player_loading' not in data


def key_event(code, *, shift=False, ctrl=False, alt=False):
    event = Mock()
    event.GetKeyCode.return_value = code
    event.ShiftDown.return_value = shift
    event.ControlDown.return_value = ctrl
    event.AltDown.return_value = alt
    event.HasAnyModifiers.return_value = shift or ctrl or alt
    return event


class Host(PlayerPanelMixin, wx.Frame):
    """The real controls on the smallest window that can hold them."""

    def __init__(self):
        super().__init__(None, size=(380, 800))
        self._closing_app = False
        self._active_name = 'TikTok'
        self.platform_data = {'TikTok': {}, 'Kwai': {}}
        self.clients = {'TikTok': Mock(pending=None, active=True), 'Kwai': Mock(pending=None, active=True)}
        self.activities = wx.Simplebook(self)
        self.shortcuts = {'toggle_like': 'Alt+L'}
        self._invoke_shortcut = Mock()
        self._show_start_menu = Mock()
        self._close_platforms = Mock(return_value=True)
        self.dispatch = Mock()
        self.view = object()
        self._build_player_tabs(self)
        self._build_player()

    def current(self):
        return self.view


@pytest.fixture
def host():
    app = wx.App(clearSigInt=False)
    frame = Host()
    frame._render_player()
    yield frame
    frame.Destroy()
    app.Destroy()


def labels(frame):
    return ['Guias' if isinstance(control, wx.Notebook) else
            control.GetLabel() if not isinstance(control, wx.Slider) else control.accessible.name
            for control in frame._player_controls()]


def test_controls_come_in_the_order_of_the_spec(host):
    assert labels(host) == [
        'Guias', 'Voltar', 'Pesquisar', 'Ocultar interface', 'Sem descrição disponível.', 'Não identificado',
        'Vídeo anterior', 'Pausar ou reproduzir', 'Próximo vídeo', 'Volume', 'Progresso',
        'Ações',
    ]
    assert host.player_focus_target is host.description_link
    # Buttons, not links: a native link read some descriptions as blank.
    assert type(host.description_link) is wx.Button
    assert type(host.author_link) is wx.Button


@pytest.mark.parametrize('attribute, action', [
    ('hide_interface_button', 'toggle_interface'),
    ('description_link', 'open_comments'), ('author_link', 'open_profile'),
    ('previous_button', 'previous_video'), ('play_button', 'toggle_playback'), ('next_button', 'next_video'),
])
def test_each_control_runs_the_action_of_its_shortcut(host, attribute, action):
    control = getattr(host, attribute)
    assert host._player_key(key_event(wx.WXK_RETURN), control) is True
    host._invoke_shortcut.assert_called_once_with(action)


def test_button_click_runs_the_same_action(host):
    event = wx.CommandEvent(wx.wxEVT_BUTTON, host.next_button.GetId())
    event.SetEventObject(host.next_button)
    host.next_button.GetEventHandler().ProcessEvent(event)
    host._invoke_shortcut.assert_called_once_with('next_video')


MENU_ACTIONS = ['toggle_like', 'open_comments', 'download_video', 'download_audio', 'toggle_favorite', 'copy_link',
                'toggle_follow', 'read_follow_status', 'not_interested', 'toggle_mute', 'toggle_auto_scroll']


def open_menu(host, choose=None):
    """Press Enter on Ações; return the item texts the menu offered."""
    shown = []

    def popup(menu, position):
        shown.extend(item.GetItemLabel() for item in menu.GetMenuItems())
        host._invoke_shortcut.assert_not_called()
        return wx.ID_NONE if choose is None else menu.GetMenuItems()[choose].GetId()

    with patch.object(host, 'GetPopupMenuSelectionFromUser', side_effect=popup), \
         patch('ui.player_panel.ctypes.windll.user32.PostMessageW'):
        assert host._player_key(key_event(wx.WXK_RETURN), host.actions_button) is True
    return shown


def test_the_actions_menu_names_toggles_by_the_confirmed_state():
    assert action_menu_items('TikTok', {'liked': True, 'favorited': False, 'following': True}) == [
        ('toggle_like', 'Descurtir'), ('open_comments', 'Comentários'), ('download_video', 'Baixar vídeo'),
        ('download_audio', 'Baixar áudio'), ('toggle_favorite', 'Salvar'), ('copy_link', 'Compartilhar'),
        ('toggle_follow', 'Deixar de seguir'), ('read_follow_status', 'Verificar se você segue'),
        ('not_interested', 'Não tenho interesse'), ('toggle_mute', 'Ativar ou desativar mudo'),
        ('toggle_auto_scroll', 'Ativar ou desativar rolagem automática')]
    assert action_menu_items('TikTok', {})[0] == ('toggle_like', 'Curtir ou descurtir')


@pytest.mark.parametrize('following, label', [
    (None, 'Seguir ou deixar de seguir'), (False, 'Seguir'), (True, 'Deixar de seguir')])
def test_the_follow_item_says_what_choosing_it_will_do(following, label):
    assert ('toggle_follow', label) in action_menu_items('TikTok', {'following': following})


def test_a_video_without_a_follow_button_has_no_follow_item():
    assert 'toggle_follow' not in dict(action_menu_items('TikTok', {'follow_button': False}))
    assert 'toggle_follow' in dict(action_menu_items('TikTok', {'follow_button': True}))


@pytest.mark.parametrize('platform', ['Instagram', 'YouTube', 'Kwai'])
def test_following_is_offered_only_where_the_change_is_confirmed(platform):
    assert 'toggle_follow' not in dict(action_menu_items(platform, {}))


def test_a_follow_state_the_page_shows_names_the_item_and_a_new_video_forgets_it(host):
    host._active_name = 'TikTok'
    host._player_states_read('TikTok', {'following': True})
    assert host.platform_data['TikTok']['following'] is True
    data = host.platform_data['TikTok']
    data['link'] = 'https://www.tiktok.com/@bia/video/2'
    apply_player_result(data, 'refresh_info', {'author': '@bia'})
    assert 'following' not in data


@pytest.mark.parametrize('index, action', list(enumerate(MENU_ACTIONS)))
def test_choosing_a_menu_item_runs_the_action_of_its_shortcut(host, index, action):
    open_menu(host, choose=index)
    host._invoke_shortcut.assert_called_once_with(action)


def test_leaving_the_menu_with_esc_runs_nothing(host):
    assert open_menu(host)[:2] == ['Curtir ou descurtir\tAlt+L', 'Comentários']
    host._invoke_shortcut.assert_not_called()


def test_space_is_left_to_the_native_buttons(host):
    # The button's own click runs the action, once.
    assert host._player_key(key_event(wx.WXK_SPACE), host.author_link) is False
    assert host._player_key(key_event(wx.WXK_SPACE), host.actions_button) is False
    host._invoke_shortcut.assert_not_called()


def test_an_ampersand_in_a_description_is_text_not_an_access_key(host):
    host._set_player_text(host.description_link, 'Tom & Jerry')
    assert host.description_link.GetLabelText() == 'Tom & Jerry'
    assert host.description_link.GetLabel() == 'Tom && Jerry'


@pytest.mark.parametrize('slider, key, action', [
    ('volume_slider', wx.WXK_RIGHT, 'volume_up'), ('volume_slider', wx.WXK_LEFT, 'volume_down'),
    ('progress_slider', wx.WXK_RIGHT, 'seek_forward_15'), ('progress_slider', wx.WXK_LEFT, 'seek_back_15'),
])
def test_slider_arrows_run_the_existing_actions(host, slider, key, action):
    assert host._player_key(key_event(key), getattr(host, slider)) is True
    host._invoke_shortcut.assert_called_once_with(action)


@pytest.mark.parametrize('key', [wx.WXK_HOME, wx.WXK_END, wx.WXK_PAGEUP, wx.WXK_PAGEDOWN])
def test_slider_keys_without_an_action_do_nothing(host, key):
    assert host._player_key(key_event(key), host.progress_slider) is True
    host._invoke_shortcut.assert_not_called()


def test_up_and_down_walk_the_controls_and_never_get_stuck_on_a_slider(host):
    focused = []
    for control in host._player_order:
        control.SetFocus = lambda c=control: focused.append(c)
    assert host._player_key(key_event(wx.WXK_DOWN), host.volume_slider) is True
    assert host._player_key(key_event(wx.WXK_UP), host.volume_slider) is True
    assert host._player_key(key_event(wx.WXK_DOWN), host.description_link) is True
    assert focused == [host.progress_slider, host.next_button, host.author_link]


def test_arrows_stop_at_the_ends_and_tab_wraps(host):
    focused = []
    for control in host._player_order:
        control.SetFocus = lambda c=control: focused.append(c)
    host._player_key(key_event(wx.WXK_UP), host.player_tabs)
    host._player_key(key_event(wx.WXK_DOWN), host.actions_button)
    assert focused == []
    host._player_key(key_event(wx.WXK_TAB), host.actions_button)
    host._player_key(key_event(wx.WXK_TAB, shift=True), host.player_tabs)
    assert focused == [host.player_tabs, host.actions_button]


@pytest.mark.parametrize('key', [wx.WXK_LEFT, wx.WXK_RIGHT])
def test_sideways_arrows_do_not_move_the_focus_off_a_button(host, key):
    assert host._player_key(key_event(key), host.actions_button) is True
    host._invoke_shortcut.assert_not_called()


def focus_event(control):
    return Mock(GetEventObject=Mock(return_value=control))


def test_the_player_remembers_the_control_to_return_to(host):
    host._player_focused(focus_event(host.actions_button))
    assert host.player_focus_target is host.actions_button
    host._focus_player_top()
    assert host.player_focus_target is host.description_link


def test_shortcut_keys_and_other_screens_are_not_taken(host):
    assert host._player_key(key_event(wx.WXK_DOWN, alt=True), host.play_button) is False
    assert host._player_key(key_event(wx.WXK_DOWN), wx.Panel(host)) is False
    assert host._player_key(key_event(ord('A')), host.play_button) is False


def test_window_key_hook_asks_the_player_first():
    frame = Mock(start_menu_page=4)
    frame.activities.GetSelection.return_value = 0
    frame._player_key.return_value = True
    event = key_event(wx.WXK_DOWN)
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=frame.actions_button):
        MainFrame._plain_shortcuts(frame, event)
    frame._player_key.assert_called_once_with(event, frame.actions_button)
    event.Skip.assert_not_called()


def test_render_shows_details_and_confirmed_names(host):
    host.platform_data['TikTok'].update(author='@ana', description='Gato\ntocando piano', paused=False,
                                        liked=True, favorited=False)
    host._render_player()
    assert host.description_link.GetLabel() == 'Gato tocando piano'
    assert host.author_link.GetLabel() == '@ana'
    assert host.play_button.GetLabel() == 'Pausar'


# What each button is comes before its text; what Enter does comes after it.
def description_name(text):
    return f'Descrição: {text} Enter abre os comentários'


def author_name(text):
    return f'Autor: {text} Enter abre os vídeos do perfil'


def test_the_description_and_the_author_say_what_they_are_and_do(host):
    host.platform_data['TikTok'].update(author='@ana', description='Gato tocando piano')
    host._render_player()
    assert host.description_link.accessible.GetName(0) == (wx.ACC_OK, description_name('Gato tocando piano.'))
    assert host.author_link.accessible.GetName(0) == (wx.ACC_OK, author_name('@ana.'))


def test_a_new_video_does_not_rename_the_focused_description_for_the_screen_reader(host):
    host.platform_data['TikTok'].update(author='@ana', description='primeiro vídeo')
    host._render_player()
    with patch('ui.player_panel.wx.Window.FindFocus', return_value=host.description_link):
        host.platform_data['TikTok'].update(author='@bia', description='segundo vídeo')
        host._render_player()
    # The screen shows the new video; the name read stays until the focus comes back.
    assert host.description_link.GetLabelText() == 'segundo vídeo'
    assert host.description_link.accessible.GetName(0) == (wx.ACC_OK, description_name('primeiro vídeo.'))
    # The author, not focused, already has its new name.
    assert host.author_link.accessible.GetName(0) == (wx.ACC_OK, author_name('@bia.'))


def test_the_focused_description_stops_saying_it_loads_once_the_video_arrives(host):
    host.platform_data['TikTok']['player_loading'] = True
    host._render_player()
    assert host.description_link.accessible.GetName(0) == (wx.ACC_OK, description_name(LOADING_TEXT))
    with patch('ui.player_panel.wx.Window.FindFocus', return_value=host.description_link):
        host.platform_data['TikTok'].pop('player_loading')
        host.platform_data['TikTok'].update(description='Gato tocando piano')
        host._render_player()
    assert host.description_link.accessible.GetName(0) == (wx.ACC_OK, description_name('Gato tocando piano.'))


def test_the_description_reached_again_reads_the_video_on_screen(host):
    host.platform_data['TikTok'].update(description='primeiro vídeo')
    host._render_player()
    with patch('ui.player_panel.wx.Window.FindFocus', return_value=host.description_link):
        host.platform_data['TikTok'].update(description='segundo vídeo')
        host._render_player()
    event = wx.FocusEvent(wx.wxEVT_SET_FOCUS, host.description_link.GetId())
    event.SetEventObject(host.description_link)
    host.description_link.GetEventHandler().ProcessEvent(event)
    assert host.description_link.accessible.GetName(0) == (wx.ACC_OK, description_name('segundo vídeo.'))
    assert host.player_focus_target is host.description_link


def test_render_does_not_rewrite_an_unchanged_name(host):
    host.platform_data['TikTok'].update(author='@ana', description='x', paused=True)
    host._render_player()
    with patch.object(host.play_button, 'SetLabel') as set_label, \
         patch.object(host.description_link, 'SetLabel') as set_text:
        host._render_player()
    set_label.assert_not_called()
    set_text.assert_not_called()


def test_loading_text_covers_a_video_that_is_being_replaced(host):
    host.platform_data['TikTok'].update(author='@ana', description='antigo', liked=True)
    host._reset_player_video('TikTok')
    host._render_player()
    assert host.description_link.GetLabel() == LOADING_TEXT
    assert open_menu(host)[0].startswith('Curtir ou descurtir')


def test_a_failed_load_stops_saying_the_video_is_loading(host):
    host._reset_player_video('TikTok')
    assert host.description_link.GetLabel() == LOADING_TEXT
    host._player_load_failed('TikTok')
    assert host.description_link.GetLabel() == 'Sem descrição disponível.'


def test_a_failed_command_reaches_the_player_before_being_announced():
    frame = Mock(_active_name='TikTok', platform_data={'TikTok': {}})
    MainFrame._platform_error(frame, 'TikTok', 'Faça login.')
    frame._player_load_failed.assert_called_once_with('TikTok')
    frame.status.assert_called_once_with('Faça login.')


def test_actions_the_platform_lacks_are_left_out_of_the_menu(host):
    host._active_name = 'Kwai'
    assert [text.split('\t')[0] for text in open_menu(host)] == [
        'Comentários', 'Baixar vídeo', 'Baixar áudio', 'Compartilhar', 'Verificar se você segue',
        'Ativar ou desativar mudo', 'Ativar ou desativar rolagem automática']


def test_sliders_tell_name_and_value_in_words(host):
    host.platform_data['TikTok'].update(volume=40, position=12, duration=45)
    host._render_player()
    assert host.volume_slider.accessible.GetName(0) == (wx.ACC_OK, 'Volume')
    assert host.volume_slider.accessible.GetValue(0) == (wx.ACC_OK, '40%')
    assert host.progress_slider.accessible.GetValue(0) == (wx.ACC_OK, '12 segundos de 45 segundos')
    assert (host.progress_slider.GetValue(), host.progress_slider.GetMax()) == (12, 45)
    assert host.volume_slider.GetValue() == 40
    assert host.volume_slider.accessible.GetName(1)[0] == wx.ACC_NOT_IMPLEMENTED


def test_sliders_expose_no_value_before_the_page_is_read(host):
    assert host.progress_slider.accessible.value == ''
    assert host.volume_slider.accessible.value == ''


def test_leaving_the_progress_forgets_a_position_that_keeps_moving(host):
    host.platform_data['TikTok'].update(position=12, duration=45)
    host._player_slider_blur(focus_event(host.progress_slider))
    assert 'position' not in host.platform_data['TikTok']
    host.platform_data['TikTok'].update(position=12, volume=40)
    host._player_slider_blur(focus_event(host.volume_slider))
    assert host.platform_data['TikTok']['position'] == 12


def test_focused_slider_keeps_its_thumb_so_the_value_is_not_spoken_twice(host):
    host.platform_data['TikTok'].update(position=12, duration=45)
    host._render_player()
    host.platform_data['TikTok']['position'] = 27
    with patch('ui.player_panel.wx.Window.FindFocus', return_value=host.progress_slider):
        host._render_player()
    assert host.progress_slider.GetValue() == 12
    assert host.progress_slider.accessible.value == '27 segundos de 45 segundos'
    host._render_player()
    assert host.progress_slider.GetValue() == 27


def test_focusing_a_slider_reads_the_position_outside_the_command_queue(host):
    host.status = Mock()
    host._player_focused(focus_event(host.progress_slider))
    client = host.clients['TikTok']
    client.execute.assert_not_called()
    with patch('ui.player_panel.wx.Window.FindFocus', return_value=host.progress_slider):
        client.read_position.call_args.args[0]({'position': 12, 'duration': 45, 'paused': False, 'volume': 0.4})
    host.status.assert_not_called()
    assert host.progress_slider.GetValue() == 12
    assert host.progress_slider.accessible.value == '12 segundos de 45 segundos'
    assert host.play_button.GetLabel() == 'Pausar'


def test_focusing_a_button_reads_nothing(host):
    host._player_focused(focus_event(host.previous_button))
    host.clients['TikTok'].read_position.assert_not_called()


LIVE_URL = 'https://www.tiktok.com/@ana/live?x=1'
CHAT_LABELS = ['Ativar ou desativar leitura do chat da live', 'Ler mensagens recentes do chat da live']


def show_page(host, url):
    host.clients['TikTok'].view.GetCurrentURL.return_value = url


def test_the_chat_comes_first_in_the_menu_only_during_a_live(host):
    show_page(host, LIVE_URL)
    assert [text.split('\t')[0] for text in open_menu(host)][:3] == CHAT_LABELS + ['Curtir ou descurtir']
    open_menu(host, choose=0)
    host._invoke_shortcut.assert_called_once_with('toggle_live_chat')
    host._invoke_shortcut.reset_mock()
    show_page(host, 'https://www.tiktok.com/@ana/video/1')
    assert not any('chat' in text for text in open_menu(host))


def test_a_tiktok_live_left_behind_adds_no_chat_to_another_platform(host):
    show_page(host, LIVE_URL)
    host._active_name = 'Kwai'
    assert not any('chat' in text for text in open_menu(host))


def test_the_menu_bar_follows_the_live_each_time_it_opens(host):
    show_page(host, 'https://www.tiktok.com/foryou')
    menu = wx.Menu()
    menu.Append(wx.ID_ANY, 'Curtir')
    host._set_up_live_menu(menu, [menu.Append(wx.ID_ANY, label) for label in CHAT_LABELS])
    texts = lambda: [item.GetItemLabel() for item in menu.GetMenuItems()]
    opened = Mock(GetMenu=Mock(return_value=menu))
    assert texts() == ['Curtir']
    for _ in range(2):
        show_page(host, LIVE_URL)
        host._sync_live_menu(opened)
        host._sync_live_menu(opened)
        assert texts() == CHAT_LABELS + ['Curtir']
        show_page(host, 'https://www.tiktok.com/foryou')
        host._sync_live_menu(opened)
        assert texts() == ['Curtir']


HINT = 'Você está em uma live. As funções do chat estão no menu Ações.'


def test_a_live_tells_once_where_the_chat_is_and_a_video_says_nothing(host):
    show_page(host, 'https://www.tiktok.com/@ana/video/1')
    assert host._live_chat_hint() == ''
    show_page(host, LIVE_URL)
    assert [host._live_chat_hint(), host._live_chat_hint()] == [HINT, '']


@pytest.mark.parametrize('action, result, spoken', [
    ('refresh_info', {'ok': True, 'author': '@ana'}, HINT),
    ('play', {'ok': True, 'paused': False}, 'Reproduzindo vídeo. ' + HINT),
])
def test_opening_a_live_announces_the_chat(action, result, spoken):
    frame = Mock(_active_name='TikTok', platform_data={'TikTok': {}})
    frame._live_chat_hint.return_value = HINT
    MainFrame._result(frame, 'TikTok', action, None, result)
    frame.status.assert_called_once_with(spoken)


def test_the_actions_button_asks_the_page_until_like_and_save_are_known(host):
    read = host.clients['TikTok'].read_position
    host._player_focused(focus_event(host.actions_button))
    read.call_args.args[0]({'position': 3, 'liked': True})
    host._player_focused(focus_event(host.actions_button))
    assert read.call_count == 2
    read.call_args.args[0]({'position': 3, 'liked': True, 'favorited': True, 'paused': True})
    assert [text.split('\t')[0] for text in open_menu(host)][:5:4] == ['Descurtir', 'Remover dos salvos']
    assert host.play_button.GetLabel() == 'Reproduzir'
    host._player_focused(focus_event(host.actions_button))
    assert read.call_count == 2


def test_a_description_with_emoji_is_shown_instead_of_crashing(host):
    text = 'Uma ida à mercearia 🍌🥺 e uma história 👀 que merece ser acompanhada até o final 🔔 ' * 3
    host.platform_data['TikTok']['description'] = text
    host._render_player()
    assert host.description_link.GetLabel() == ' '.join(text.split())


def test_the_description_height_grows_with_the_text_up_to_a_limit():
    from ui.player_panel import MAX_DESCRIPTION_LINES, wrapped_lines
    assert wrapped_lines(100, 300) == 1
    assert wrapped_lines(700, 300) == 3
    assert wrapped_lines(90000, 300) == MAX_DESCRIPTION_LINES
    assert wrapped_lines(0, 300) == 1


def test_the_tabs_name_the_feed_and_the_two_lists(host):
    tabs = host.player_tabs
    assert [tabs.GetPageText(index) for index in range(tabs.GetPageCount())] == [
        'Feed inicial', 'Vídeos curtidos', 'Vídeos favoritos']
    assert tabs.GetSelection() == 0
    # Left and Right belong to the tabs; on a button they are swallowed.
    assert host._player_key(key_event(wx.WXK_RIGHT), tabs) is False
    assert host._player_key(key_event(wx.WXK_RIGHT), host.back_button) is True
    assert tabs.GetSelection() == 0


def test_a_tab_runs_the_action_that_already_exists(host):
    host.open_library, host.home = Mock(), Mock()
    host._reopen_library = Mock(return_value=False)
    host._open_player_tab(1)
    host._open_player_tab(2)
    host._open_player_tab(0)
    assert [call.args for call in host.open_library.call_args_list] == [('liked',), ('favorites',)]
    host.home.assert_called_once_with(keep_focus=False)


def test_a_list_this_session_already_has_comes_back_without_loading(host):
    host.open_library = Mock()
    host._reopen_library = Mock(return_value=True)
    host._open_player_tab(1)
    host._reopen_library.assert_called_once_with('liked')
    host.open_library.assert_not_called()


def test_a_tab_opens_only_once_the_person_stays_on_it(host):
    from ui.player_panel import TAB_SETTLE_MS
    host._active_name = 'TikTok'
    event = Mock()
    event.GetSelection.return_value, event.GetOldSelection.return_value = 1, 0
    with patch('ui.player_panel.wx.CallLater') as later:
        host._player_tab_changed(event)
        first = later.return_value
        event.GetSelection.return_value = 2
        host._player_tab_changed(event)
    first.Stop.assert_called_once_with()  # the tab passed through opens nothing
    assert later.call_args.args == (TAB_SETTLE_MS, host._open_changed_tab, 2)


@pytest.mark.parametrize('kind_index, page, list_kind, timer, opens', [
    (1, 2, 'liked', False, False),       # its list is on screen: Enter goes into it
    (1, 2, 'liked', True, True),         # still waiting to open: Enter opens it now
    (2, 2, 'liked', False, True),        # another tab's list is shown: open this one
    (0, 0, None, False, False),          # the feed is on screen: Enter goes into the Player
])
def test_enter_on_a_tab_goes_into_it_and_never_loads_it_again(host, kind_index, page, list_kind, timer, opens):
    host.player_tabs.ChangeSelection(kind_index)
    host.activities.GetSelection = Mock(return_value=page)
    host._list_kind = list_kind
    host._tab_timer = Mock() if timer else None
    host._open_player_tab, host._player_move = Mock(), Mock()
    host.results_list = Mock()
    host._enter_player_tab()
    assert host._open_player_tab.called is opens
    if kind_index:
        host.results_list.SetFocus.assert_called_once_with()
    else:
        host._player_move.assert_called_once_with(host.player_tabs, 1, wrap=False)


@pytest.mark.parametrize('platform, start, key, message', [
    ('Instagram', 0, wx.WXK_RIGHT, 'O Instagram não tem a lista de vídeos curtidos.'),
    ('YouTube', 1, wx.WXK_RIGHT, 'O YouTube Shorts não tem a lista de vídeos favoritos.'),
    ('Kwai', 0, wx.WXK_RIGHT, 'O Kwai não tem a lista de vídeos curtidos.'),
])
def test_a_tab_the_platform_lacks_is_refused_with_a_message(host, platform, start, key, message):
    host._active_name = platform
    host.status = Mock()
    host.player_tabs.ChangeSelection(start)
    # Used here, so the native control never shows the tab as selected.
    assert host._player_key(key_event(key), host.player_tabs) is True
    host.status.assert_called_once_with(message)
    assert host.player_tabs.GetSelection() == start


def test_a_tab_the_platform_has_is_left_to_the_native_control(host):
    host.status = Mock()
    for platform, start, key in (('TikTok', 0, wx.WXK_RIGHT), ('TikTok', 1, wx.WXK_RIGHT),
                                 ('YouTube', 0, wx.WXK_RIGHT), ('Instagram', 0, wx.WXK_LEFT),
                                 ('TikTok', 2, wx.WXK_RIGHT)):
        host._active_name = platform
        host.player_tabs.ChangeSelection(start)
        assert host._player_key(key_event(key), host.player_tabs) is False
    host.status.assert_not_called()


def test_a_refused_tab_reached_with_the_mouse_goes_back(host):
    host._active_name = 'Instagram'
    host.status, host.open_library = Mock(), Mock()
    host.player_tabs.ChangeSelection(1)
    event = Mock()
    event.GetSelection.return_value, event.GetOldSelection.return_value = 1, 0
    host._player_tab_changed(event)
    assert host.player_tabs.GetSelection() == 0
    host.status.assert_called_once_with('O Instagram não tem a lista de vídeos curtidos.')
    host.open_library.assert_not_called()


def test_the_selected_tab_follows_what_is_open_without_running_anything(host):
    host.open_library, host.home = Mock(), Mock()
    host.platform_data['TikTok']['player_tab'] = 'liked'
    host._render_player()
    assert host.player_tabs.GetSelection() == 1
    host.platform_data['TikTok'].pop('player_tab')
    host._render_player()
    assert host.player_tabs.GetSelection() == 0
    host.open_library.assert_not_called()
    host.home.assert_not_called()


def test_each_button_tells_the_shortcut_of_its_action(host):
    from ui.shortcuts import DEFAULT_SHORTCUTS
    host.shortcuts = dict(DEFAULT_SHORTCUTS, toggle_like='Ctrl+L')
    host.platform_data['TikTok']['paused'] = False
    host._render_player()
    assert host.play_button.GetLabel() == 'Pausar Alt+P'
    assert host.next_button.GetLabel() == 'Próximo vídeo Alt+Seta para baixo'
    # The key in use, not the default one.
    assert open_menu(host)[:2] == ['Curtir ou descurtir\tCtrl+L', 'Comentários\tAlt+Shift+C']
    # Ações has no shortcut of its own; Voltar shares the start menu's.
    assert host.actions_button.GetLabel() == 'Ações'
    assert host.back_button.GetLabel() == 'Voltar Alt+M'
    assert host.search_button.GetLabel() == 'Pesquisar Alt+E'
    assert host.hide_interface_button.GetLabel() == 'Ocultar interface Alt+O'
    assert host.volume_slider.accessible.GetName(0) == (
        wx.ACC_OK, 'Volume Alt+Shift+Seta para baixo e Alt+Shift+Seta para cima')
    assert host.progress_slider.accessible.GetName(0) == (
        wx.ACC_OK, 'Progresso Alt+Shift+Seta para esquerda e Alt+Shift+Seta para direita')


def test_the_search_button_opens_the_search_and_says_what_to_do(host):
    host._invoke_shortcut = Mock()
    host.status = Mock()
    host._player_invoke(host.search_button)
    host._invoke_shortcut.assert_called_once_with('search')
    host.status.assert_called_once_with('Pesquise aqui: digite o que procura e pressione Enter.')


def test_the_play_button_reads_again_because_playback_changes_by_itself(host):
    host.platform_data['TikTok']['paused'] = False
    host._render_player()
    host._player_focused(focus_event(host.play_button))
    host.clients['TikTok'].read_position.call_args.args[0]({'position': 3, 'paused': True})
    assert host.play_button.GetLabel() == 'Reproduzir'


def test_a_failed_position_read_is_not_announced(host):
    host.status = Mock()
    host._player_position_read('TikTok', None)
    host.status.assert_not_called()
    assert 'position' not in host.platform_data['TikTok']


def test_back_closes_the_platforms_and_shows_the_start_menu(host):
    assert host._player_key(key_event(wx.WXK_RETURN), host.back_button) is True
    host._close_platforms.assert_called_once_with()
    host._show_start_menu.assert_called_once_with()
    host._invoke_shortcut.assert_not_called()


def test_back_stays_while_a_platform_cannot_be_closed(host):
    host._close_platforms.return_value = False
    host.back_to_start_menu()
    host._show_start_menu.assert_not_called()


def test_back_drops_a_tab_that_was_only_passed_through(host):
    host._tab_timer = timer = Mock()
    host.back_to_start_menu()
    timer.Stop.assert_called_once_with()
    assert host._tab_timer is None


def test_page_result_reaches_the_player_through_the_frame():
    frame = Mock(_active_name='TikTok', platform_data={'TikTok': {}})
    MainFrame._result(frame, 'TikTok', 'toggle_like', None, {'ok': True, 'state': True})
    assert frame.platform_data['TikTok']['liked'] is True
    frame._restore_fields.assert_called_once_with()
    frame.status.assert_called_once_with('Curtida adicionada.')


def test_video_change_stays_silent():
    frame = Mock(_active_name='TikTok', platform_data={'TikTok': {'liked': True}})
    MainFrame._result(frame, 'TikTok', 'next_video', None, {'ok': True, 'author': '@bia', 'description': 'd'})
    frame.status.assert_not_called()
    assert 'liked' not in frame.platform_data['TikTok']


def test_a_like_the_page_shows_names_the_button_without_a_click():
    data = {'link': 'a', 'player_link': 'a'}
    apply_player_result(data, 'position', {'position': 1, 'liked': True})
    assert toggle_label('liked', data['liked']) == 'Descurtir'
    apply_player_result(data, 'position', {'position': 1, 'liked': False})
    assert toggle_label('liked', data['liked']) == 'Curtir'
    # A read that says nothing keeps what was known.
    apply_player_result(data, 'position', {'position': 1})
    assert data['liked'] is False


def test_the_feed_reached_on_the_tabs_leaves_the_focus_there_and_speaks_after_the_tab():
    frame = Mock(_active_name='TikTok', platform_data={'TikTok': {'player_tab': 'liked'}},
                 clients={'TikTok': Mock()})
    frame._show_player_page.return_value = True
    MainFrame.home(frame, keep_focus=True)
    frame.focus_controls.assert_not_called()
    frame._tab_news.assert_called_once_with('Voltando ao feed do TikTok...')
    assert 'player_tab' not in frame.platform_data['TikTok']


def test_news_from_the_tabs_waits_for_the_tab_name():
    frame = Mock()
    frame.player_tabs.HasFocus.return_value = True
    MainFrame._tab_news(frame, 'Carregando...')
    frame.status.assert_called_once_with('Carregando...', interrupt=False)


def reopen_on_return(host):
    """Bring the window back with the focus on Ações; return the mock that reopens the menu."""
    with patch('ui.player_panel.wx.CallLater', side_effect=lambda ms, f, *a: f(*a)), \
         patch.object(host, 'IsActive', return_value=True), \
         patch.object(host.actions_button, 'IsShownOnScreen', return_value=True), \
         patch('ui.player_panel.wx.Window.FindFocus', return_value=host.actions_button), \
         patch.object(host, '_open_actions_menu') as reopen:
        host._actions_menu_activation(True)
    return reopen


def test_a_window_switch_keeps_the_actions_menu_until_the_window_returns(host):
    with patch.object(host, '_window_in_front', return_value=False), \
         patch('ui.player_panel.alt_held', return_value=False), \
         patch('ui.player_panel.popup_menu_sound') as sound:
        host._menu_back_timer = closing = Mock()
        open_menu(host)
    sound.assert_not_called()
    closing.Stop.assert_called_once_with()
    host._actions_menu_activation(False)
    reopen_on_return(host).assert_called_once_with()
    assert host._actions_menu_left is False


def test_the_alt_of_alt_tab_closing_the_menu_still_brings_it_back(host):
    # Alt closes the menu while this window is still in front; the switch comes after.
    with patch.object(host, '_window_in_front', return_value=True), \
         patch('ui.player_panel.alt_held', return_value=True), \
         patch('ui.player_panel.wx.CallLater') as later, \
         patch('ui.player_panel.popup_menu_sound') as sound:
        open_menu(host)
    sound.assert_not_called()
    later.assert_called_once()
    host._actions_menu_activation(False)
    reopen_on_return(host).assert_called_once_with()


def test_alt_without_a_window_switch_leaves_the_menu_closed(host):
    with patch.object(host, '_window_in_front', return_value=True), \
         patch('ui.player_panel.alt_held', return_value=True), \
         patch('ui.player_panel.wx.CallLater'):
        open_menu(host)
    with patch('ui.player_panel.alt_held', return_value=False), \
         patch('ui.player_panel.wx.CallLater', side_effect=lambda ms, f, *a: f(*a)):
        host._wait_for_alt_release(400)
    assert host._actions_menu_left is False
    reopen_on_return(host).assert_not_called()


def test_esc_closes_the_actions_menu_for_good(host):
    with patch.object(host, '_window_in_front', return_value=True), \
         patch('ui.player_panel.alt_held', return_value=False), \
         patch('ui.player_panel.popup_menu_sound') as sound:
        open_menu(host)
    sound.assert_called_once_with(host, False)
    host._actions_menu_activation(False)
    reopen_on_return(host).assert_not_called()


def test_the_menu_does_not_come_back_where_the_focus_moved(host):
    host._actions_menu_left = True
    with patch.object(host, 'IsActive', return_value=True), \
         patch('ui.player_panel.wx.Window.FindFocus', return_value=host.next_button), \
         patch.object(host, '_open_actions_menu') as reopen:
        host._reopen_actions_menu()
    reopen.assert_not_called()
    assert host._actions_menu_left is False


def test_voltar_carries_the_key_of_the_start_menu(host):
    host.shortcuts = {'back_to_start_menu': 'Alt+M'}
    host._render_player()
    assert host.back_button.GetLabel() == 'Voltar Alt+M'


def test_the_hidden_page_says_how_to_bring_the_controls_back(host):
    host.shortcuts['toggle_interface'] = 'Alt+O'
    host._build_hidden_page()
    page = host.hidden_page_panel
    assert page.accessible.GetName(0) == (
        wx.ACC_OK, 'Interface oculta: Alt+O mostra os controles; F6 entra na página.')
    # A shortcut changed or cleared in the settings is what the page says next.
    host.shortcuts['toggle_interface'] = ''
    assert page.accessible.GetName(0) == (
        wx.ACC_OK, 'Interface oculta: O menu Player mostra os controles; F6 entra na página.')
