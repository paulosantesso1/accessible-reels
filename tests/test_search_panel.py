"""The search screen announces each step and is walked like the Player."""
import time
from unittest.mock import Mock, patch

import pytest
import wx

from tiktok.search import SearchResult
from ui.app_frame import MainFrame
from ui.search_panel import SearchPanelMixin, search_done_message

FIRST = SearchResult('https://www.tiktok.com/@a/video/1', '@a', 'Primeiro')
SECOND = SearchResult('https://www.tiktok.com/@b/video/2', '@b', 'Segundo')


def key_event(code, modifiers=False):
    event = Mock()
    event.GetKeyCode.return_value = code
    event.HasAnyModifiers.return_value = modifiers
    return event


class Host(SearchPanelMixin, wx.Frame):
    """The real controls, in a window that is never shown."""

    def __init__(self):
        super().__init__(None)
        self._active_name = 'TikTok'
        self.platform_data = {'TikTok': {}}
        self.activities = Mock(GetSelection=Mock(return_value=2))
        self.query_field = wx.TextCtrl(self)
        self.results_list = wx.ListBox(self, choices=['um', 'dois', 'três'])
        self.load_more_button = wx.Button(self, label='Carregar mais resultados')
        self.feed_button = wx.Button(self, label='Voltar ao feed')
        self.load_more_results, self.home, self.return_to_results = Mock(), Mock(), Mock()
        self.view = object()
        self.focused = []
        for control in (self.query_field, self.results_list, self.load_more_button, self.feed_button):
            control.SetFocus = lambda c=control: self.focused.append(c)

    def current(self):
        return self.view


@pytest.fixture
def host():
    app = wx.App(clearSigInt=False)
    frame = Host()
    yield frame
    frame.Destroy()
    app.Destroy()


def test_down_walks_from_the_field_to_the_load_more_button(host):
    assert host._search_key(key_event(wx.WXK_DOWN), host.query_field) is True
    host.results_list.SetSelection(1)
    assert host._search_key(key_event(wx.WXK_DOWN), host.results_list) is False  # the list moves by itself
    host.results_list.SetSelection(2)
    assert host._search_key(key_event(wx.WXK_DOWN), host.results_list) is True
    assert host._search_key(key_event(wx.WXK_DOWN), host.load_more_button) is True
    assert host._search_key(key_event(wx.WXK_DOWN), host.feed_button) is True  # stops at the end
    assert host.focused == [host.results_list, host.load_more_button, host.feed_button]


def test_up_leaves_the_list_only_from_its_first_item(host):
    host.results_list.SetSelection(1)
    assert host._search_key(key_event(wx.WXK_UP), host.results_list) is False
    host.results_list.SetSelection(0)
    assert host._search_key(key_event(wx.WXK_UP), host.results_list) is True
    assert host.focused == [host.query_field]


def test_arrows_go_past_an_empty_list_and_a_disabled_button(host):
    host.results_list.Clear()
    host.load_more_button.Disable()
    host._search_key(key_event(wx.WXK_DOWN), host.query_field)
    host._search_key(key_event(wx.WXK_UP), host.feed_button)
    assert host.focused == [host.feed_button, host.query_field]


def test_enter_runs_the_buttons_and_is_left_to_the_field(host):
    assert host._search_key(key_event(wx.WXK_RETURN), host.load_more_button) is True
    host.load_more_results.assert_called_once_with()
    assert host._search_key(key_event(wx.WXK_RETURN), host.feed_button) is True
    host.home.assert_called_once_with()
    assert host._search_key(key_event(wx.WXK_RETURN), host.query_field) is False


def test_typing_shortcuts_and_other_screens_are_not_taken(host):
    assert host._search_key(key_event(wx.WXK_LEFT), host.query_field) is False
    assert host._search_key(key_event(wx.WXK_DOWN, modifiers=True), host.query_field) is False
    assert host._search_key(key_event(wx.WXK_LEFT), host.load_more_button) is True
    host.activities.GetSelection.return_value = 0
    assert host._search_key(key_event(wx.WXK_DOWN), host.query_field) is False
    assert host.focused == []


@pytest.mark.parametrize('page, data, leaves', [
    (0, {'is_list_mode': True, 'results': (FIRST,)}, True),
    (0, {'is_list_mode': False, 'results': (FIRST,)}, False),
    (0, {}, False),
    (2, {'is_list_mode': True, 'results': (FIRST,)}, False),
])
def test_esc_leaves_only_a_video_opened_from_a_list(host, page, data, leaves):
    host.activities.GetSelection.return_value = page
    host.platform_data['TikTok'] = data
    assert host._leave_list_video(host.query_field) is leaves
    assert host.return_to_results.called is leaves


def test_esc_inside_the_network_page_stays_with_the_page(host):
    host.activities.GetSelection.return_value = 0
    host.platform_data['TikTok'] = {'is_list_mode': True, 'results': (FIRST,)}
    assert host._leave_list_video(host.view) is False


def test_window_key_hook_takes_esc_back_to_the_list():
    frame = Mock(start_menu_page=4, hidden_page=5)
    frame.activities.GetSelection.return_value = 0
    frame._leave_list_video.return_value = True
    event = key_event(wx.WXK_ESCAPE)
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=None):
        MainFrame._plain_shortcuts(frame, event)
    frame._leave_list_video.assert_called_once()
    event.Skip.assert_not_called()


def test_done_messages_count_the_results():
    assert search_done_message(1).startswith('Pesquisa concluída. 1 resultado.')
    assert search_done_message(12).startswith('Pesquisa concluída. 12 resultados.')
    assert search_done_message(20, 8) == '8 resultados novos no fim da lista. Total: 20.'
    assert search_done_message(13, 1) == '1 resultado novo no fim da lista. Total: 13.'
    assert search_done_message(12, 0) == 'Nenhum resultado novo. A lista continua com 12.'


def test_done_messages_of_a_profile_count_its_videos():
    assert search_done_message(1, profile=True).startswith('Vídeos do perfil carregados. 1 vídeo.')
    assert search_done_message(30, profile=True).startswith('Vídeos do perfil carregados. 30 vídeos.')
    assert search_done_message(40, 10, profile=True) == '10 vídeos novos no fim da lista. Total: 40.'
    assert search_done_message(40, 0, profile=True) == 'Nenhum vídeo novo. A lista continua com 40.'


def test_a_profile_list_is_named_for_the_profile():
    frame = Mock(_list_kind=None)
    frame.results_list.GetName.return_value = 'Resultados da pesquisa'
    SearchPanelMixin._name_results(frame, 'profile')
    frame.results_list.SetName.assert_called_once_with('Vídeos do perfil')
    frame.search_progress_label.SetLabel.assert_called_once_with('Carregando vídeos do perfil...')
    frame.results_list.Show.assert_called_once_with(True)


def test_enter_announces_the_search_before_the_page_loads():
    frame = Mock(_active_name='TikTok', platform_data={'TikTok': {}}, clients={'TikTok': Mock(pending=None)})
    frame.query_field.GetValue.return_value = ' gatos '
    MainFrame.search(frame)
    frame.status.assert_called_once_with(
        'Pesquisando gatos no TikTok. A lista abre quando os resultados chegarem.')
    frame._set_search_loading.assert_called_once_with(True)


@pytest.mark.parametrize('loading, after_load, spoken', [(True, Mock(), False), (False, Mock(), True), (True, None, True)])
def test_the_page_loading_does_not_talk_over_a_running_search(loading, after_load, spoken):
    frame = Mock(_active_name='TikTok', _closing_app=False, _pending_page_focus=None, _search_loading=loading,
                 clients={'TikTok': Mock(active=True, after_load=after_load)})
    MainFrame.loaded(frame, 'TikTok')
    assert frame.status.called is spoken


@pytest.mark.parametrize('list_mode, after_load, spoken', [(True, Mock(), False), (False, Mock(), True),
                                                       (True, None, True)])
def test_a_video_opened_from_a_list_does_not_say_the_page_loaded(list_mode, after_load, spoken):
    """Opening and playback are already announced; F5 or the feed still say it."""
    frame = Mock(_active_name='TikTok', _closing_app=False, _pending_page_focus=None, _search_loading=False,
                 platform_data={'TikTok': {'is_list_mode': list_mode}},
                 clients={'TikTok': Mock(active=True, after_load=after_load)})
    MainFrame.loaded(frame, 'TikTok')
    assert frame.status.called is spoken


@pytest.mark.parametrize('argument, before, message', [
    (None, (), 'Pesquisa concluída. 2 resultados. Use as setas para escolher e Enter para abrir.'),
])
def test_results_open_the_list_and_are_announced(argument, before, message):
    frame = Mock(_active_name='TikTok', platform_data={'TikTok': {'results': before}}, clients={'TikTok': Mock()})
    frame._restore_fields.side_effect = lambda: setattr(frame, '_results', frame.platform_data['TikTok']['results'])
    raw = [{'url': item.url, 'author': item.author, 'description': item.description} for item in (FIRST, SECOND)]
    MainFrame._result(frame, 'TikTok', 'collect_search_results', argument, {'ok': True, 'results': raw})
    frame._show_list_screen.assert_called_once_with()
    frame.results_list.SetFocus.assert_called_once_with()
    frame.status.assert_called_once_with(message)


# The search is read on a hidden page; each growth of the list reaches _search_update.

def raw(count, start=1):
    return [{'url': f'https://www.tiktok.com/@a/video/{i}', 'author': '@a', 'description': f'Vídeo {i}'}
            for i in range(start, start + count)]


def use_list_helpers(frame, page=2):
    """The list screen is on the panel; the real rules decide what is said."""
    frame.activities.GetSelection.return_value = page
    for name in ('_list_on_screen', '_list_news', '_give_up_unopened_list'):
        setattr(frame, name, (lambda method: lambda *args: method(frame, *args))(getattr(MainFrame, name)))


@pytest.fixture(autouse=True)
def focus_in_search_field():
    """No wx.App here: the focus is where Enter was pressed unless a test says otherwise."""
    with patch('ui.search_panel.wx.Window.FindFocus', return_value=None) as find:
        yield find


def search_frame(results=(), active='TikTok'):
    worker = Mock(limit=150, shown=len(results), created=time.monotonic())
    frame = Mock(_active_name=active, _closing_app=False, _library_worker=worker,
                 platform_data={'TikTok': {'results': tuple(results), 'search_url': 'https://www.tiktok.com/search'}})
    use_list_helpers(frame)
    return frame, worker


def test_the_list_waits_for_the_first_twenty_results():
    frame, worker = search_frame()
    MainFrame._search_update(frame, worker, 'TikTok', raw(5), False)
    frame._show_library_results.assert_not_called()
    frame.status.assert_not_called()
    frame.SetStatusText.assert_called_once_with('Pesquisando no TikTok: 5 resultados...')


def test_the_list_opens_with_the_first_results_and_keeps_loading():
    frame, worker = search_frame()
    MainFrame._search_update(frame, worker, 'TikTok', raw(20), False)
    assert len(frame.platform_data['TikTok']['results']) == 20
    frame._show_library_results.assert_called_once()
    frame.results_list.SetFocus.assert_called_once_with()
    frame._set_search_loading.assert_called_once_with(False)
    frame.status.assert_called_once_with('20 primeiros resultados. O restante carrega sozinho. '
                                         'Use as setas para escolher e Enter para abrir.')


def test_the_first_results_leave_the_focus_where_the_person_went_meanwhile():
    frame, worker = search_frame()
    with patch('ui.search_panel.wx.Window.FindFocus', return_value=Mock(name='page')):
        MainFrame._search_update(frame, worker, 'TikTok', raw(20), False)
    frame._show_library_results.assert_called_once()
    frame.results_list.SetFocus.assert_not_called()


def test_the_first_results_take_the_focus_from_the_search_field():
    frame, worker = search_frame()
    with patch('ui.search_panel.wx.Window.FindFocus', return_value=frame.query_field):
        MainFrame._search_update(frame, worker, 'TikTok', raw(20), False)
    frame.results_list.SetFocus.assert_called_once_with()


def test_a_profile_list_takes_the_focus_as_a_tab_list_and_plays_its_sound():
    frame, worker = search_frame()
    frame.platform_data['TikTok']['profile_list'] = True
    frame._take_focus_for_list.return_value = 'Seta para baixo entra na lista. '
    with patch('ui.search_panel.play_sound') as sound:
        MainFrame._search_update(frame, worker, 'TikTok', raw(20), False)
    frame._take_focus_for_list.assert_called_once_with()
    frame.results_list.SetFocus.assert_not_called()
    sound.assert_called_once_with('lista')
    frame.status.assert_called_once_with('Seta para baixo entra na lista. 20 primeiros vídeos. '
                                         'O restante carrega sozinho. Use as setas para escolher e Enter para abrir.')


def test_a_profile_still_loading_counts_its_videos():
    frame, worker = search_frame()
    frame.platform_data['TikTok']['profile_list'] = True
    MainFrame._search_update(frame, worker, 'TikTok', raw(5), False)
    frame.SetStatusText.assert_called_once_with('Carregando o perfil no TikTok: 5 vídeos...')


def test_later_results_join_the_list_without_moving_the_focus_or_talking():
    shown = [SearchResult(**item) for item in raw(20)]
    frame, worker = search_frame(shown)
    MainFrame._search_update(frame, worker, 'TikTok', raw(30), False)
    assert len(frame.platform_data['TikTok']['results']) == 30
    assert frame.platform_data['TikTok']['results'][:20] == tuple(shown)
    frame.results_list.SetFocus.assert_not_called()
    frame.status.assert_not_called()
    frame.SetStatusText.assert_called_once_with('Carregando resultados: 30...')


def test_the_end_of_a_batch_is_said_once():
    frame, worker = search_frame([SearchResult(**item) for item in raw(150)])
    worker.limit, worker.shown = 300, 150
    MainFrame._search_update(frame, worker, 'TikTok', raw(160), True)
    frame.status.assert_called_once_with('10 resultados novos no fim da lista. Total: 160.')
    frame._set_search_loading.assert_called_once_with(False)


def test_a_short_search_says_it_is_complete():
    frame, worker = search_frame()
    MainFrame._search_update(frame, worker, 'TikTok', raw(3), True)
    frame.status.assert_called_once_with(search_done_message(3))


def test_the_list_never_passes_the_limit():
    frame, worker = search_frame()
    MainFrame._search_update(frame, worker, 'TikTok', raw(200), True)
    assert len(frame.platform_data['TikTok']['results']) == 150


@pytest.mark.parametrize('active, page', [('YouTube', 2), ('TikTok', 0), ('TikTok', 4)])
def test_leaving_before_the_list_opened_gives_the_search_up_in_silence(active, page):
    frame, worker = search_frame(active=active)
    use_list_helpers(frame, page)
    MainFrame._search_update(frame, worker, 'TikTok', raw(20), False)
    assert frame.platform_data['TikTok']['results'] == ()
    frame._cancel_library.assert_called_once_with()
    frame._set_search_loading.assert_called_once_with(False)
    frame.results_list.SetFocus.assert_not_called()
    frame.status.assert_not_called()


def test_leaving_after_the_list_opened_loads_the_rest_without_talking():
    frame, worker = search_frame([SearchResult(**item) for item in raw(20)])
    use_list_helpers(frame, 0)
    MainFrame._search_update(frame, worker, 'TikTok', raw(40), True)
    assert len(frame.platform_data['TikTok']['results']) == 40
    frame.status.assert_not_called()
    frame.SetStatusText.assert_called_once_with('20 resultados novos no fim da lista. Total: 40.')
    frame.results_list.SetFocus.assert_not_called()


def test_an_error_after_leaving_is_not_spoken():
    frame, worker = search_frame([SearchResult(**item) for item in raw(40)])
    use_list_helpers(frame, 0)
    MainFrame._search_error(frame, worker, 'TikTok', 'O carregamento demorou demais.')
    frame.status.assert_not_called()


def test_an_old_search_page_is_ignored():
    frame, worker = search_frame()
    MainFrame._search_update(frame, Mock(), 'TikTok', raw(20), True)
    assert frame.platform_data['TikTok']['results'] == ()


def test_nothing_found_tries_the_visible_page_where_f6_reaches_a_login():
    frame, worker = search_frame()
    MainFrame._search_update(frame, worker, 'TikTok', [], True)
    frame._search_found_nothing.assert_called_once_with('TikTok')
    MainFrame._search_found_nothing(frame, 'TikTok')
    frame._search_on_page.assert_called_once_with('TikTok', 'https://www.tiktok.com/search')
    frame.status.assert_called_once_with('Ainda sem resultados. Tentando pela página do TikTok...')


def test_an_error_after_the_list_opened_keeps_what_was_found():
    frame, worker = search_frame([SearchResult(**item) for item in raw(40)])
    MainFrame._search_error(frame, worker, 'TikTok', 'O carregamento demorou demais.')
    frame.status.assert_called_once_with('Não foi possível carregar o restante da lista. 40 resultados disponíveis.')
    frame._search_on_page.assert_not_called()


def test_load_more_goes_on_from_the_open_page():
    frame, worker = search_frame([SearchResult(**item) for item in raw(150)])
    worker.busy, worker.profile_url = False, 'https://www.tiktok.com/search'
    frame.clients = {'TikTok': Mock()}
    MainFrame.load_more_results(frame)
    worker.more.assert_called_once_with(300, 150)
    frame._start_search_worker.assert_not_called()
    frame.status.assert_called_once_with('Carregando mais resultados...')


def test_load_more_waits_for_the_list_still_loading():
    frame, worker = search_frame([SearchResult(**item) for item in raw(30)])
    worker.busy, worker.profile_url = True, 'https://www.tiktok.com/search'
    frame.clients = {'TikTok': Mock()}
    MainFrame.load_more_results(frame)
    worker.more.assert_not_called()
    frame.status.assert_called_once_with('A lista ainda está carregando.')


def test_load_more_works_while_another_networks_liked_videos_load():
    from ui.background_library import BackgroundLibrary
    frame, _worker = search_frame([SearchResult(**item) for item in raw(30)])
    with patch('ui.background_library.wx'), patch('ui.background_library.html2'), \
            patch('ui.background_library.WebViewClient'):
        frame._library_worker = BackgroundLibrary(Mock(), 'liked', 'https://www.youtube.com/playlist?list=LL',
                                                  Mock(), Mock(), platform='YouTube')
    frame.clients = {'TikTok': Mock()}
    MainFrame.load_more_results(frame)
    frame._start_search_worker.assert_called_once_with('TikTok', 'https://www.tiktok.com/search', 180, 30)
    frame.status.assert_called_once_with('Carregando mais resultados...')


def test_the_hidden_search_page_stays_open_at_the_limit_and_resumes():
    from ui.background_library import BackgroundSearch
    worker = BackgroundSearch.__new__(BackgroundSearch)
    worker.kind, worker.platform, worker.created, worker.steps, worker.step_began = 'search', 'TikTok', 0.0, 0, None
    worker.done, worker.busy, worker._resume, worker.timer = False, True, False, Mock()
    worker.limit, worker.updates = 150, []
    worker.on_update = lambda w, results, finished: worker.updates.append((len(results), finished))
    worker.client = Mock()
    worker.close = Mock()
    assert worker._argument() == {'limit': 150, 'resume': False}
    worker._stepped({'ok': True, 'results': [1] * 150, 'done': True})
    assert worker.updates == [(150, True)] and worker.busy is False
    worker.close.assert_not_called()
    with patch('ui.background_library.wx.CallLater'):
        worker.more(300, 150)
    assert worker.busy is True
    assert worker.client.execute.call_args.args[:2] == ('search_step', {'limit': 300, 'resume': True})


def test_opening_the_search_starts_from_an_empty_field(host):
    """Alt+E and the Pesquisar button both reach dispatch('search')."""
    host.query_field.ChangeValue('gatos')
    frame = Mock(_active_name='TikTok', clients={'TikTok': Mock(pending=None)}, query_field=host.query_field,
                 auto_scroll_enabled=False)
    frame._tiktok_follow_verification_active.return_value = False
    MainFrame.dispatch(frame, 'search')
    assert host.query_field.GetValue() == ''
    frame._focus_query.assert_called_once_with()


def test_a_search_with_no_results_keeps_the_text_to_be_fixed():
    frame = Mock(_active_name='TikTok', platform_data={'TikTok': {}}, clients={'TikTok': Mock()}, _results=())
    frame._restore_fields.side_effect = lambda: None
    frame._try_instagram_search_fallback.return_value = False
    MainFrame._result(frame, 'TikTok', 'collect_search_results', None, {'ok': True, 'results': []})
    frame.query_field.ChangeValue.assert_not_called()
    frame.query_field.Clear.assert_not_called()
    frame._focus_query.assert_called_once_with()


@pytest.mark.parametrize('kind, data, list_shown', [
    ('liked', {'library': 'liked'}, True),
    (None, {}, True),
    (None, {'library': 'liked'}, False),
])
def test_a_tab_shows_only_its_list_and_the_search_never_shows_a_tabs_videos(host, kind, data, list_shown):
    host.platform_data['TikTok'] = data
    host.query_label, host.list_help = wx.StaticText(host), wx.StaticText(host)
    host.player_tabs, host._sync_player_tabs = Mock(), Mock()
    host._show_list_screen(kind)
    for control in (host.query_label, host.query_field, host.load_more_button, host.feed_button):
        assert control.IsShown() is (kind is None)
    assert host.results_list.IsShown() is list_shown
    host.activities.SetSelection.assert_called_once_with(2)


def test_the_list_of_a_tab_stays_with_its_platform():
    frame = Mock(_active_name='Instagram', _list_kind='liked', _list_platform='TikTok')
    frame.activities.GetSelection.return_value = 2
    SearchPanelMixin._leave_other_platform_list(frame)
    frame._show_player_page.assert_called_once_with()
    frame._show_player_page.reset_mock()
    frame._list_kind = None  # the search follows the platform, as always
    SearchPanelMixin._leave_other_platform_list(frame)
    frame._show_player_page.assert_not_called()



class Screen(SearchPanelMixin, wx.Frame):
    """The real search page, built as the app builds it, below real tabs, in a window never shown."""

    def __init__(self):
        super().__init__(None)
        self.player_tabs = wx.Notebook(self)
        self.activities = wx.Simplebook(self)
        for _ in range(2):  # the Player and the comments come before the search
            self.activities.AddPage(wx.Panel(self.activities), '')
        self.platform_data, self._active_name = {'TikTok': {}}, 'TikTok'
        for handler in ('search', '_query_key_down', 'open_result', '_result_selected', '_results_key_down',
                        'load_more_results', '_keep_tab_in_app', 'home', '_sync_player_tabs'):
            setattr(self, handler, Mock())
        MainFrame._build_search(self)


@pytest.fixture
def screen():
    app = wx.App(clearSigInt=False)
    frame = Screen()
    yield frame
    frame.Destroy()
    app.Destroy()


def test_the_search_shortcut_on_a_tab_list_shows_the_field(screen):
    screen._show_list_screen('liked')
    screen._focus_query()
    assert screen.query_field.IsShown() and screen._list_kind is None


def test_tab_on_a_tab_list_goes_only_to_the_tabs(screen):
    screen._show_list_screen('liked')
    screen.activities.GetSelection = Mock(return_value=2)
    screen.live_chat_list = screen.live_chat_details_field = None  # the other pages are not built here
    event = Mock(GetEventObject=Mock(return_value=screen.results_list))
    event.GetKeyCode.return_value = wx.WXK_TAB
    event.ControlDown.return_value = event.AltDown.return_value = event.ShiftDown.return_value = False
    with patch.object(screen.player_tabs, 'SetFocus') as tabs:
        MainFrame._keep_tab_in_app(screen, event)
    tabs.assert_called_once_with()


def tab_list_keys(screen, count, loading=True):
    screen._show_list_screen('liked')
    screen.results_list.Set([f'v{i}' for i in range(count)])
    screen.activities.GetSelection = Mock(return_value=2)
    screen.status, screen._search_loading = Mock(), loading
    moved = []
    for control in (screen.player_tabs, screen.results_list):
        control.SetFocus = lambda c=control: moved.append(c)
    return moved


def test_down_on_a_tab_list_still_loading_says_so(screen):
    moved = tab_list_keys(screen, 0)
    assert screen._search_key(key_event(wx.WXK_DOWN), screen.results_list) is True
    assert moved == []
    screen.status.assert_called_once_with('A lista ainda está carregando.')


def test_down_on_an_empty_tab_list_that_finished_says_nothing_untrue(screen):
    tab_list_keys(screen, 0, loading=False)
    screen._search_key(key_event(wx.WXK_DOWN), screen.results_list)
    screen.status.assert_not_called()


def test_up_on_a_tab_list_goes_back_to_the_tabs(screen):
    moved = tab_list_keys(screen, 0)
    screen._search_key(key_event(wx.WXK_UP), screen.results_list)
    assert moved == [screen.player_tabs]


def profile_list_keys(screen, loading=True):
    screen._show_list_screen()
    screen.platform_data['TikTok']['profile_list'] = True
    screen.activities.GetSelection = Mock(return_value=2)
    screen.status, screen._search_loading = Mock(), loading
    moved = []
    for control in (screen.player_tabs, screen.query_field, screen.results_list,
                    screen.load_more_button, screen.feed_button):
        control.SetFocus = lambda c=control: moved.append(c)
    return moved


def test_down_on_a_profile_list_still_loading_stays_and_says_so(screen):
    moved = profile_list_keys(screen)
    assert screen._search_key(key_event(wx.WXK_DOWN), screen.results_list) is True
    assert moved == []
    screen.status.assert_called_once_with('A lista ainda está carregando.')


def test_down_from_the_field_reaches_a_profile_list_still_loading(screen):
    moved = profile_list_keys(screen)
    screen._search_key(key_event(wx.WXK_DOWN), screen.query_field)
    assert moved == [screen.results_list]


def test_an_empty_search_list_is_still_passed_over(screen):
    moved = profile_list_keys(screen, loading=False)
    screen.platform_data['TikTok'].pop('profile_list')
    screen._search_key(key_event(wx.WXK_DOWN), screen.query_field)
    assert screen.results_list not in moved


def test_arrows_walk_a_tab_list_and_leave_only_at_its_edges(screen):
    moved = tab_list_keys(screen, 3)
    screen.results_list.SetSelection(1)
    assert screen._search_key(key_event(wx.WXK_DOWN), screen.results_list) is False
    assert screen._search_key(key_event(wx.WXK_UP), screen.results_list) is False
    assert moved == []


@pytest.mark.parametrize('where, moved, hint', [
    ('tabs', False, 'Seta para baixo entra na lista. '),
    ('list', True, ''),
    ('nowhere', True, ''),
    ('page', False, ''),  # F6 into the site meanwhile: the person stays there
])
def test_a_list_that_arrives_takes_the_focus_only_where_it_was_awaited(screen, where, moved, hint):
    page = wx.Panel(screen)
    focused = {'tabs': screen.player_tabs, 'list': screen.results_list, 'nowhere': None, 'page': page}[where]
    screen.panel = wx.Panel(screen)
    with patch('ui.search_panel.wx.Window.FindFocus', return_value=focused), \
            patch.object(screen.results_list, 'SetFocus') as list_focus:
        assert screen._take_focus_for_list() == hint
    assert list_focus.called is moved
