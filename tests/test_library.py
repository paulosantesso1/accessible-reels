"""Liked/saved video lists: shortcuts, navigation flow, collection and batch download."""
from __future__ import annotations

import threading
from unittest.mock import MagicMock, Mock, patch

import pytest
import wx

from tiktok.search import LIBRARY_LIMIT, SearchResult, normalize_search_results
from ui.app_frame import LIBRARY_FIRST_BATCH, LIBRARY_NAMES, MainFrame
from ui.background_library import SLOW_STEP_PAUSE_MS, STEP_PAUSE_MS
from ui.download_controls import DownloadControlsMixin, already_downloaded
from ui.shortcuts import ACCELERATOR_SPECS, DEFAULT_SHORTCUTS, normalize_shortcut
from ui.webview_client import ACTIONS, PLATFORM_URLS


def mock_frame():
    frame = Mock()
    frame.auto_scroll_enabled = False
    frame._closing_app = False
    frame._active_name = 'TikTok'
    frame.clients = {'TikTok': Mock(pending=None)}
    frame.platform_data = {'TikTok': {}}
    frame._tab_news.side_effect = lambda message: frame.status(message)
    return frame


def test_library_shortcuts_are_registered_and_unique():
    assert DEFAULT_SHORTCUTS['open_liked'] == 'Alt+Shift+L'
    assert DEFAULT_SHORTCUTS['open_favorites'] == 'Alt+Shift+F'
    assert DEFAULT_SHORTCUTS['download_list'] == 'Ctrl+Shift+L'
    assert len(set(DEFAULT_SHORTCUTS.values())) == len(DEFAULT_SHORTCUTS)
    specs = {action: (modifiers, key) for action, modifiers, key in ACCELERATOR_SPECS}
    assert specs['open_liked'] == (wx.ACCEL_ALT | wx.ACCEL_SHIFT, ord('L'))
    assert specs['open_favorites'] == (wx.ACCEL_ALT | wx.ACCEL_SHIFT, ord('F'))
    assert specs['download_list'] == (wx.ACCEL_CTRL | wx.ACCEL_SHIFT, ord('L'))
    # The existing like/save toggles keep their own keys.
    assert normalize_shortcut(DEFAULT_SHORTCUTS['toggle_like']) == 'Alt+L'
    assert normalize_shortcut(DEFAULT_SHORTCUTS['toggle_favorite']) == 'Alt+F'


@pytest.mark.parametrize('action,method,argument', [
    ('open_liked', 'open_library', 'liked'),
    ('open_favorites', 'open_library', 'favorites'),
])
def test_shortcut_invokes_library_opening(action, method, argument):
    frame = mock_frame()
    MainFrame._invoke_shortcut(frame, action)
    getattr(frame, method).assert_called_once_with(argument)


def test_download_list_shortcut_starts_batch_download():
    frame = mock_frame()
    MainFrame._invoke_shortcut(frame, 'download_list')
    frame.start_list_download.assert_called_once_with()


def use_library_screen(frame, ready):
    """Run the real steps that open the list screen."""
    use_list_helpers(frame)
    for client in frame.clients.values():
        client.ready = ready
    for name in ('_show_library_screen', '_open_library_page', '_own_profile_read', '_await_library'):
        setattr(frame, name, (lambda method: lambda *args: method(frame, *args))(getattr(MainFrame, name)))


def test_open_library_loads_home_then_asks_for_own_profile():
    frame = mock_frame()
    use_library_screen(frame, ready=False)
    MainFrame.open_library(frame, 'liked')
    frame.network.SetStringSelection.assert_called_once_with('TikTok')
    kwargs = frame.open_network.call_args.kwargs
    assert kwargs['url'] == PLATFORM_URLS['TikTok'] and kwargs['quiet'] is True
    kwargs['after_load']()
    frame.dispatch.assert_called_once_with('own_profile', 'liked')
    frame._reset_library_state.assert_called_once_with('TikTok')
    assert frame.status.call_args.args[0] == 'Carregando seus vídeos curtidos do TikTok...'


def test_an_open_page_is_kept_and_the_list_starts_even_during_a_command():
    frame = mock_frame()
    frame.clients['TikTok'].pending = {'action': 'refresh_info'}
    use_library_screen(frame, ready=True)
    MainFrame.open_library(frame, 'favorites')
    frame.open_network.assert_called_once_with(quiet=True)
    frame.clients['TikTok'].set_active.assert_called_with(False)
    frame.status.assert_called_once_with('Carregando seus vídeos favoritos do TikTok...')
    frame.clients['TikTok'].read_own_profile.call_args.args[0]('https://www.tiktok.com/@ana')
    frame._start_library_worker.assert_called_once_with('TikTok', 'favorites', 'https://www.tiktok.com/@ana')


def test_a_page_that_does_not_tell_the_account_loads_the_feed():
    frame = mock_frame()
    use_library_screen(frame, ready=True)
    MainFrame.open_library(frame, 'liked')
    frame.clients['TikTok'].read_own_profile.call_args.args[0](None)
    frame._start_library_worker.assert_not_called()
    assert frame.open_network.call_args.kwargs['url'] == PLATFORM_URLS['TikTok']


def test_an_account_read_after_leaving_the_list_is_ignored():
    frame = mock_frame()
    use_library_screen(frame, ready=True)
    MainFrame.open_library(frame, 'liked')
    frame.activities.GetSelection.return_value = 0
    frame.clients['TikTok'].read_own_profile.call_args.args[0]('https://www.tiktok.com/@ana')
    frame._start_library_worker.assert_not_called()


def test_open_library_ignores_unknown_kind():
    frame = mock_frame()
    MainFrame.open_library(frame, 'followers')
    frame.open_network.assert_not_called()


def test_own_profile_result_starts_the_background_worker():
    frame = mock_frame()
    MainFrame._result(frame, 'TikTok', 'own_profile', 'favorites',
                      {'ok': True, 'profile_url': 'https://www.tiktok.com/@ana'})
    frame._start_library_worker.assert_called_once_with('TikTok', 'favorites', 'https://www.tiktok.com/@ana')


def test_own_profile_without_login_reports_the_error_and_stops_loading():
    frame = mock_frame()
    MainFrame._result(frame, 'TikTok', 'own_profile', 'liked',
                      {'ok': False, 'error': 'Entre na sua conta do TikTok pela página (F6) para ver seus vídeos.'})
    frame._platform_error.assert_called_once()
    frame._start_library_worker.assert_not_called()


ANA, BIA = 'https://www.tiktok.com/@ana', 'https://www.tiktok.com/@bia'


def test_the_first_opening_waits_for_the_page_to_find_the_profile():
    frame = mock_frame()
    MainFrame.open_library(frame, 'liked')
    frame._start_library_worker.assert_not_called()
    MainFrame._result(frame, 'TikTok', 'own_profile', 'liked', {'ok': True, 'profile_url': ANA})
    assert frame.platform_data['TikTok']['own_profile_url'] == ANA


def test_a_profile_found_before_starts_the_reading_at_once_and_is_confirmed():
    frame = mock_frame()
    frame._show_library_screen.return_value = False  # the TikTok page is still to be opened
    frame._read_known_profile.side_effect = lambda kind: MainFrame._read_known_profile(frame, kind)
    frame.platform_data['TikTok']['own_profile_url'] = ANA
    MainFrame.open_library(frame, 'liked')
    frame._start_library_worker.assert_called_once_with('TikTok', 'liked', ANA, silence=False)
    MainFrame._result(frame, 'TikTok', 'own_profile', 'liked', {'ok': True, 'profile_url': ANA})
    frame._start_library_worker.assert_called_once()  # not read twice
    assert 'library_guess' not in frame.platform_data['TikTok']


def test_another_account_makes_the_reading_start_over_on_its_profile():
    frame = mock_frame()
    frame._show_library_screen.return_value = False  # the TikTok page is still to be opened
    frame._read_known_profile.side_effect = lambda kind: MainFrame._read_known_profile(frame, kind)
    frame.platform_data['TikTok'].update(own_profile_url=ANA, library='liked', results=('old',))
    MainFrame.open_library(frame, 'liked')
    MainFrame._result(frame, 'TikTok', 'own_profile', 'liked', {'ok': True, 'profile_url': BIA})
    assert frame._start_library_worker.call_args.args == ('TikTok', 'liked', BIA)
    data = frame.platform_data['TikTok']
    assert data['own_profile_url'] == BIA
    frame._reset_library_state.assert_called_once_with('TikTok')


def test_a_logged_out_page_stops_the_reading_of_the_remembered_profile():
    frame = mock_frame()
    frame._show_library_screen.return_value = False  # the TikTok page is still to be opened
    frame._read_known_profile.side_effect = lambda kind: MainFrame._read_known_profile(frame, kind)
    frame.platform_data['TikTok']['own_profile_url'] = ANA
    MainFrame.open_library(frame, 'liked')
    frame._cancel_library.reset_mock()
    MainFrame._result(frame, 'TikTok', 'own_profile', 'liked', {'ok': False, 'error': 'Entre na sua conta.'})
    frame._cancel_library.assert_called_once_with()
    frame._platform_error.assert_called_once()


def test_a_profile_read_from_the_open_page_is_remembered():
    frame = mock_frame()
    frame._list_on_screen.return_value = True
    frame.platform_data['TikTok']['player_tab'] = 'liked'
    MainFrame._own_profile_read(frame, 'liked', ANA)
    assert frame.platform_data['TikTok']['own_profile_url'] == ANA
    frame._start_library_worker.assert_called_once_with('TikTok', 'liked', ANA)


def make_results(count):
    return [{'url': f'https://www.tiktok.com/@a/video/{1000 + i}', 'author': '@a', 'description': f'v{i}'}
            for i in range(count)]


def use_list_helpers(frame, page=2):
    """The list screen is on the panel; the real rules decide what is said."""
    frame.activities.GetSelection.return_value = page
    for name in ('_list_on_screen', '_list_news', '_give_up_unopened_list'):
        setattr(frame, name, (lambda method: lambda *args: method(frame, *args))(getattr(MainFrame, name)))
    frame._enter_list.side_effect = lambda: frame.results_list.SetFocus() or True
    frame._take_focus_for_list.side_effect = lambda: frame.results_list.SetFocus() or ''


def library_frame(active=True):
    frame = mock_frame()
    frame._results = ()
    frame._active_name = 'TikTok' if active else 'Instagram'
    worker = object()
    frame._library_worker = worker
    frame.platform_data = {'TikTok': {}}
    frame._show_library_results.side_effect = lambda results, replace: setattr(frame, '_results', results)
    use_list_helpers(frame)
    return frame, worker


def update(frame, worker, count, finished=False, kind='liked', name='TikTok', results=None):
    MainFrame._library_update(frame, worker, name, kind, results or make_results(count), finished)


def test_library_results_accept_more_than_fifty_items():
    assert len(normalize_search_results(make_results(120))) == 50
    assert len(normalize_search_results(make_results(120), LIBRARY_LIMIT)) == 120


def test_list_waits_for_the_first_batch_before_opening():
    frame, worker = library_frame()
    update(frame, worker, 9)
    frame.results_list.SetFocus.assert_not_called()
    assert 'results' not in frame.platform_data['TikTok']
    frame.SetStatusText.assert_called()


def test_list_opens_with_fifty_and_keeps_loading_in_the_background():
    frame, worker = library_frame()
    update(frame, worker, 50)
    data = frame.platform_data['TikTok']
    assert len(data['results']) == 50 and data['library'] == 'liked'
    frame.results_list.SetFocus.assert_called_once()
    frame._set_search_loading.assert_called_with(False)
    message = frame.status.call_args.args[0]
    assert '50 primeiros vídeos curtidos' in message and 'carrega sozinho' in message
    assert 'Alt+L descurte' in message
    assert frame._library_worker is worker


def test_later_batches_are_appended_silently_and_completion_is_announced():
    frame, worker = library_frame()
    update(frame, worker, 50)
    frame.status.reset_mock()
    update(frame, worker, 120)
    assert len(frame.platform_data['TikTok']['results']) == 120
    assert frame._show_library_results.call_args.args[1] is False
    frame.status.assert_not_called()
    frame.results_list.SetFocus.assert_called_once()
    update(frame, worker, 130, finished=True)
    message = frame.status.call_args.args[0]
    assert 'Lista completa: 130 vídeos curtidos' in message
    assert frame._library_worker is None


def test_small_list_opens_complete_without_waiting():
    frame, worker = library_frame()
    update(frame, worker, 3, finished=True, kind='favorites')
    message = frame.status.call_args.args[0]
    assert '3 vídeos favoritos' in message and 'Alt+F remove dos favoritos' in message
    assert 'Ctrl+Shift+L' in message
    assert frame._library_worker is None


def test_a_list_loaded_from_the_tabs_leaves_the_focus_there_and_says_how_to_enter_it():
    frame, worker = library_frame()
    frame._take_focus_for_list.side_effect = lambda: 'Seta para baixo entra na lista. '
    update(frame, worker, 12)
    frame.results_list.SetFocus.assert_not_called()
    assert 'Seta para baixo entra na lista' in frame.status.call_args.args[0]


def test_a_tab_list_left_for_the_search_finishes_without_talking():
    frame, worker = library_frame()
    update(frame, worker, 12)
    frame.status.reset_mock()
    frame._list_kind = None  # Alt+E: the same page is now the search
    update(frame, worker, 20, finished=True)
    frame.status.assert_not_called()
    assert 'Lista completa' in frame.SetStatusText.call_args.args[0]


def test_empty_library_explains_privacy():
    frame, worker = library_frame()
    update(frame, worker, 0, finished=True)
    message = frame.status.call_args.args[0]
    assert 'Nenhum vídeo curtido' in message and 'privada' in message


def test_stale_worker_updates_are_ignored():
    frame, _worker = library_frame()
    update(frame, object(), 80)
    frame.status.assert_not_called()
    assert 'results' not in frame.platform_data['TikTok']


def test_changing_network_before_the_list_opened_gives_it_up_in_silence():
    frame, worker = library_frame(active=False)
    update(frame, worker, 60)
    assert 'results' not in frame.platform_data['TikTok']
    frame._cancel_library.assert_called_once_with()
    frame._show_library_results.assert_not_called()
    frame.status.assert_not_called()


def test_leaving_the_list_screen_after_it_opened_keeps_loading_without_talking():
    frame, worker = library_frame()
    update(frame, worker, 60)
    frame.status.reset_mock()
    frame.activities.GetSelection.return_value = 0
    update(frame, worker, 80, finished=True)
    assert len(frame.platform_data['TikTok']['results']) == 80
    frame.status.assert_not_called()
    assert 'Lista completa' in frame.SetStatusText.call_args.args[0]


def test_error_after_the_list_opened_keeps_what_was_loaded():
    frame, worker = library_frame()
    update(frame, worker, 70)
    MainFrame._library_error(frame, worker, 'TikTok', 'liked', 'A página não respondeu.')
    message = frame.status.call_args.args[0]
    assert 'restante da lista' in message and '70 vídeos disponíveis' in message
    frame._platform_error.assert_not_called()


def test_error_before_the_list_opened_is_reported_as_a_platform_error():
    frame, worker = library_frame()
    MainFrame._library_error(frame, worker, 'TikTok', 'liked', 'Entre na sua conta.')
    frame._platform_error.assert_called_once_with('TikTok', 'Entre na sua conta.')


def test_a_new_search_cancels_the_library_and_clears_its_marker():
    frame = mock_frame()
    frame.platform_data['TikTok']['library'] = 'liked'
    frame._results = ()
    MainFrame._result(frame, 'TikTok', 'collect_search_results', None, {'ok': True, 'results': make_results(2)})
    frame._cancel_library.assert_called_once()
    assert 'library' not in frame.platform_data['TikTok']


def test_show_library_results_appends_only_new_items_without_resetting_the_list():
    frame = mock_frame()
    old = tuple(SearchResult(**item) for item in make_results(3))
    new = tuple(SearchResult(**item) for item in make_results(5))
    frame._results = old
    MainFrame._show_library_results(frame, new, False)
    assert [call.args[0] for call in frame.results_list.Append.call_args_list] == [item.label for item in new[3:]]
    frame.results_list.Set.assert_not_called()
    assert frame._results == new


def test_show_library_results_replaces_the_list_when_it_is_new():
    frame = mock_frame()
    frame._results = ()
    new = tuple(SearchResult(**item) for item in make_results(2))
    MainFrame._show_library_results(frame, new, True)
    frame.results_list.Set.assert_called_once_with([item.label for item in new])
    frame.results_list.SetSelection.assert_called_once_with(0)


def test_starting_a_worker_silences_the_home_feed_and_replaces_the_previous_worker():
    frame = mock_frame()
    frame._library_worker = None
    with patch('ui.background_library.BackgroundLibrary') as worker_class, \
            patch('ui.app_frame.wx.Window.FindFocus', return_value=frame.player_tabs), \
            patch('ui.app_frame.wx.CallAfter') as later:
        MainFrame._start_library_worker(frame, 'TikTok', 'liked', 'https://www.tiktok.com/@ana')
    later.assert_called_once_with(frame._keep_focus, frame.player_tabs)
    frame.clients['TikTok'].set_active.assert_called_with(False)
    worker_class.return_value.start.assert_called_once()
    assert frame._library_worker is worker_class.return_value
    assert worker_class.call_args.args[1:3] == ('liked', 'https://www.tiktok.com/@ana')


@pytest.mark.parametrize('where, taken_back', [('nowhere', True), ('window', True), ('list', False),
                                               ('field', False)])
def test_a_focus_lost_to_the_hidden_page_comes_back_where_it_was(where, taken_back):
    frame = mock_frame()
    frame._closing_app = False
    focused = {'nowhere': None, 'window': frame.panel, 'list': frame.results_list,
               'field': frame.query_field}[where]
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=focused):
        MainFrame._keep_focus(frame, frame.player_tabs)
    assert frame.player_tabs.SetFocus.called is taken_back
    frame.results_list.SetFocus.assert_not_called()


def test_a_focus_check_after_the_place_is_gone_does_nothing():
    frame = mock_frame()
    frame._closing_app = False
    frame.player_tabs.IsShownOnScreen.return_value = False
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=None):
        MainFrame._keep_focus(frame, frame.player_tabs)
    frame.player_tabs.SetFocus.assert_not_called()


def test_the_hidden_reading_page_can_never_take_the_focus():
    from ui.background_library import BackgroundLibrary
    with patch('ui.background_library.wx.Panel') as panel, patch('ui.background_library.html2') as html2, \
            patch('ui.background_library.WebViewClient'):
        BackgroundLibrary(Mock(), 'liked', 'https://www.tiktok.com/@ana', Mock(), Mock())
    panel.return_value.Disable.assert_called_once_with()
    html2.WebView.New.return_value.SetCanFocus.assert_called_with(False)


def stepping_worker(fast_until):
    from ui.background_library import BackgroundLibrary
    worker = BackgroundLibrary.__new__(BackgroundLibrary)
    worker.kind, worker.done, worker.platform, worker.created = 'liked', False, 'TikTok', 0.0
    worker.steps, worker.step_began, worker.fast_until, worker.slowed = 0, None, fast_until, False
    worker.on_update = Mock()
    return worker


@pytest.mark.parametrize('read, pause', [(14, STEP_PAUSE_MS), (49, STEP_PAUSE_MS), (50, SLOW_STEP_PAUSE_MS),
                                         (300, SLOW_STEP_PAUSE_MS)])
def test_the_list_is_read_fast_until_it_opens_and_slowly_after(read, pause):
    worker = stepping_worker(50)
    with patch('ui.background_library.wx.CallLater') as later:
        worker._stepped({'ok': True, 'results': make_results(read), 'done': False})
    assert later.call_args.args == (pause, worker._step)


def test_a_search_page_keeps_its_fast_pace():
    worker = stepping_worker(None)
    with patch('ui.background_library.wx.CallLater') as later:
        worker._stepped({'ok': True, 'results': make_results(300), 'done': False})
    assert later.call_args.args[0] == STEP_PAUSE_MS


def test_the_app_asks_for_speed_only_until_the_first_batch():
    frame = mock_frame()
    frame._library_worker = None
    with patch('ui.background_library.BackgroundLibrary') as worker_class, patch('ui.app_frame.wx.CallAfter'):
        MainFrame._start_library_worker(frame, 'TikTok', 'liked', ANA)
    assert worker_class.call_args.kwargs['fast_until'] == LIBRARY_FIRST_BATCH


def test_library_names_cover_both_tabs():
    assert LIBRARY_NAMES == {'liked': 'curtidos', 'favorites': 'favoritos'}
    assert {'own_profile', 'library_step'} <= ACTIONS


def test_background_library_steps_until_the_page_reports_done():
    from ui.background_library import BackgroundLibrary
    worker = BackgroundLibrary.__new__(BackgroundLibrary)
    worker.kind, worker.done = 'liked', False
    worker.platform, worker.created, worker.steps, worker.step_began = 'TikTok', 0.0, 0, None
    worker.fast_until = None
    worker.updates, worker.closed = [], False
    worker.on_update = lambda w, results, finished: worker.updates.append((len(results), finished))
    worker.on_error = Mock()
    worker.close = lambda: setattr(worker, 'closed', True)
    with patch('ui.background_library.wx.CallLater') as call_later:
        worker._stepped({'ok': True, 'results': [1, 2], 'done': False})
        assert call_later.called and not worker.closed
        worker._stepped({'ok': True, 'results': [1, 2, 3], 'done': True})
    assert worker.updates == [(2, False), (3, True)]
    assert worker.closed


def test_background_library_reports_page_errors():
    from ui.background_library import BackgroundLibrary
    worker = BackgroundLibrary.__new__(BackgroundLibrary)
    worker.kind, worker.done = 'liked', False
    worker.platform, worker.created, worker.steps, worker.step_began = 'TikTok', 0.0, 0, None
    worker.fast_until = None
    worker.on_error = Mock()
    worker.timer = worker.load_timer = None
    worker.restarts, worker.step_generation = 0, 1
    worker.client = Mock(generation=1)
    worker.host = Mock()
    with patch('ui.background_library.wx.CallAfter'):
        worker._stepped({'ok': False, 'error': 'Não encontrei a aba Curtidos'})
    worker.on_error.assert_called_once()
    assert 'Curtidos' in worker.on_error.call_args.args[1]


def test_background_library_starts_again_when_the_site_replaces_the_page():
    from ui.background_library import MAX_RESTARTS, BackgroundLibrary
    worker = BackgroundLibrary.__new__(BackgroundLibrary)
    worker.done, worker.started, worker.restarts, worker.step_generation = False, True, 0, 1
    worker.client, worker._wait_for_settled_load, worker.failed = Mock(generation=2), Mock(), Mock()
    for _ in range(MAX_RESTARTS):
        worker._stepped({'ok': False, 'error': 'A página mudou.'})
    assert worker._wait_for_settled_load.call_count == MAX_RESTARTS and worker.started is False
    worker.failed.assert_not_called()
    worker._stepped({'ok': False, 'error': 'A página mudou.'})
    worker.failed.assert_called_once_with('A página mudou.')


def test_each_library_step_logs_its_timing_without_addresses_or_text():
    from ui.background_library import BackgroundLibrary
    worker = BackgroundLibrary.__new__(BackgroundLibrary)
    worker.kind, worker.done, worker.platform = 'liked', False, 'TikTok'
    worker.created, worker.steps, worker.step_began, worker.fast_until = 0.0, 0, None, None
    worker.on_update = Mock()
    # The app's own logger, whatever handlers an earlier test left on it.
    with patch('ui.background_library.wx.CallLater'), patch('ui.background_library.get_logger') as get_logger:
        worker._stepped({'ok': True, 'done': False, 'results': [{'url': 'https://www.tiktok.com/@ana/video/1'}],
                         'timing': {'open_ms': 4200, 'scroll_ms': 1700, 'cards': 30, 'visibility': 'hidden',
                                    'extra': 'https://example.test/?token=secret'}})
    lines = [call.args[0] % call.args[1:] for call in get_logger.return_value.info.call_args_list]
    line = next(line for line in lines if 'Library timing' in line)
    assert 'step=1' in line and 'results=1' in line
    assert 'open_ms=4200 scroll_ms=1700 cards=30 visibility=hidden' in line
    assert 'tiktok.com' not in line and 'secret' not in line


def test_step_timing_keeps_only_known_numbers():
    from ui.background_library import step_timing
    assert step_timing({}) == ''
    assert step_timing({'timing': 'lento'}) == ''
    assert step_timing({'timing': {'open_ms': 'muito', 'cards': True, 'visibility': '<script>',
                                   'scroll_ms': 700.9}}) == 'scroll_ms=700'


@pytest.mark.parametrize(('platform', 'filename', 'url', 'different_url'), [
    ('TikTok', 'TikTok - titulo [7693578549004881170].mp4', 'https://www.tiktok.com/@a/video/7693578549004881170', 'https://www.tiktok.com/@a/video/7693578549004881171'),
    ('Instagram', 'Instagram - titulo [ABC_123].mp4', 'https://www.instagram.com/reel/ABC_123/', 'https://www.instagram.com/reel/XYZ_999/'),
    ('YouTube', 'YouTube - titulo [AbCdEfGhI_j].mp4', 'https://www.youtube.com/shorts/AbCdEfGhI_j', 'https://www.youtube.com/shorts/ZZZzzzzzzzz'),
])
def test_already_downloaded_matches_the_video_id_in_the_file_name(platform, filename, url, different_url, tmp_path):
    (tmp_path / filename).write_bytes(b'x')
    (tmp_path / 'notas [outro].txt').write_bytes(b'x')
    assert already_downloaded(tmp_path, url)
    assert not already_downloaded(tmp_path, different_url)
    assert not already_downloaded(tmp_path / 'missing', url)


class BatchHarness(DownloadControlsMixin):
    def __init__(self, results):
        self._closing_app = False
        self._results = results
        self._active_name = 'TikTok'
        self._download_busy = False
        self._list_download = None
        self._download_folder = None
        self.messages = []
        self.current = lambda: True

    def status(self, message):
        self.messages.append(message)

    def _download_notify(self, _message):
        pass


def test_batch_download_skips_existing_counts_failures_and_reports(tmp_path):
    items = tuple(SearchResult(**item) for item in make_results(4))
    (tmp_path / 'TikTok - x [1001].mp4').write_bytes(b'x')
    harness = BatchHarness(items)
    calls = []

    def fake_download(url, platform, folder, progress):
        calls.append(url)
        if url.endswith('1002'):
            raise RuntimeError('privado')
        return tmp_path / 'novo.mp4'

    job = {'cancel': threading.Event()}
    finished = []
    harness._list_download_finished = lambda *args: finished.append(args)
    with patch('ui.download_controls.download_video', fake_download), \
            patch('ui.download_controls.LIST_DOWNLOAD_PAUSE', 0), \
            patch('ui.download_controls.wx.CallAfter', lambda function, *args: function(*args)):
        harness._list_download_worker('TikTok', items, tmp_path, job)
    assert [url[-4:] for url in calls] == ['1000', '1002', '1003']
    _job, done, skipped, failed, total, _folder = finished[0]
    assert (done, skipped, failed, total) == (2, 1, 1, 4)


def test_batch_download_stops_when_cancelled(tmp_path):
    items = tuple(SearchResult(**item) for item in make_results(5))
    harness = BatchHarness(items)
    job = {'cancel': threading.Event()}
    finished = []
    harness._list_download_finished = lambda *args: finished.append(args)
    calls = []

    def fake_download(url, platform, folder, progress):
        calls.append(url)
        job['cancel'].set()
        return tmp_path / 'novo.mp4'

    with patch('ui.download_controls.download_video', fake_download), \
            patch('ui.download_controls.LIST_DOWNLOAD_PAUSE', 0), \
            patch('ui.download_controls.wx.CallAfter', lambda function, *args: function(*args)):
        harness._list_download_worker('TikTok', items, tmp_path, job)
    assert len(calls) == 1
    assert finished[0][1] == 1


def test_batch_download_requires_a_list():
    harness = BatchHarness(())
    harness.start_list_download()
    assert 'lista de vídeos' in harness.messages[-1]
    assert harness._list_download is None


def test_batch_download_refuses_while_another_download_runs():
    harness = BatchHarness(tuple(SearchResult(**item) for item in make_results(2)))
    harness._download_busy = True
    harness.start_list_download()
    assert 'andamento' in harness.messages[-1]


def test_finishing_a_batch_releases_the_download_lock_and_summarises(tmp_path):
    harness = BatchHarness(())
    harness._download_busy = True
    job = {'cancel': threading.Event()}
    harness._list_download = job
    harness._list_download_finished(job, 3, 1, 2, 6, tmp_path)
    assert harness._download_busy is False and harness._list_download is None
    message = harness.messages[-1]
    assert '3 baixados' in message and '1 já existiam' in message and '2 com falha' in message
    assert 'concluído' in message


def test_batch_download_waits_for_the_list_to_finish_loading():
    harness = BatchHarness(tuple(SearchResult(**item) for item in make_results(2)))
    harness._library_worker = Mock(busy=True, platform='TikTok')
    harness.start_list_download()
    assert 'carregando em segundo plano' in harness.messages[-1]
    assert harness._list_download is None


@pytest.mark.parametrize('worker', [
    Mock(busy=False, platform='TikTok'),   # a finished search, whose page stays open for more
    Mock(busy=True, platform='YouTube'),   # another network's liked videos, still loading
])
def test_batch_download_takes_a_complete_list_while_a_hidden_page_stays_open(tmp_path, worker):
    harness = BatchHarness(tuple(SearchResult(**item) for item in make_results(2)))
    harness._library_worker = worker
    dialog = MagicMock()
    dialog.return_value.__enter__.return_value.ShowModal.return_value = wx.ID_OK
    dialog.return_value.__enter__.return_value.GetPath.return_value = str(tmp_path)
    with patch('ui.download_controls.wx.DirDialog', dialog), \
            patch('ui.download_controls.save_download_folder', side_effect=lambda folder: folder), \
            patch('ui.download_controls.threading.Thread') as thread:
        harness.start_list_download()
    thread.return_value.start.assert_called_once_with()
    assert harness.messages == [f'Baixando 2 vídeos para {tmp_path}. Use o mesmo atalho para cancelar.']


def shorts(count):
    return [{'url': f'https://www.youtube.com/shorts/abcdefghi{i:02d}', 'author': '', 'description': f'short {i}'}
            for i in range(count)]


def test_alt_shift_l_on_youtube_lists_the_liked_shorts():
    frame = mock_frame()
    frame._active_name = 'YouTube'
    MainFrame.open_library(frame, 'liked')
    frame._open_youtube_library.assert_called_once_with('liked')
    frame.open_network.assert_not_called()


def test_instagram_has_no_liked_or_saved_list():
    frame = mock_frame()
    frame._active_name = 'Instagram'
    MainFrame.open_library(frame, 'liked')
    frame.open_network.assert_not_called()
    frame._open_youtube_library.assert_not_called()
    assert 'Instagram' in frame.status.call_args.args[0]


def test_youtube_has_no_saved_list():
    frame = mock_frame()
    MainFrame._open_youtube_library(frame, 'favorites')
    frame.open_network.assert_not_called()
    assert 'só existe a lista de curtidos' in frame.status.call_args.args[0]


@pytest.mark.parametrize('ready', [True, False])
def test_youtube_library_starts_the_worker_at_once(ready):
    frame = mock_frame()
    frame._active_name = 'YouTube'
    frame.clients = {'YouTube': Mock(pending=None)}
    frame.platform_data = {'YouTube': {}}
    use_library_screen(frame, ready=ready)
    MainFrame._open_youtube_library(frame, 'liked')
    frame.network.SetStringSelection.assert_called_once_with('YouTube')
    assert frame.open_network.call_args.kwargs.get('url') == (
        None if ready else 'https://www.youtube.com/playlist?list=LL')
    frame._start_library_worker.assert_called_once_with('YouTube', 'liked', 'https://www.youtube.com/playlist?list=LL')
    frame._reset_library_state.assert_called_once_with('YouTube')


def test_youtube_list_opens_with_fifty_shorts_and_announces_the_rest_in_background():
    frame, worker = library_frame()
    frame._active_name = 'YouTube'
    frame.platform_data = {'YouTube': {}}
    frame.clients = {'YouTube': Mock()}
    update(frame, worker, 50, name='YouTube', results=shorts(50))
    assert len(frame.platform_data['YouTube']['results']) == 50
    assert frame.platform_data['YouTube']['library'] == 'liked'
    frame.clients['YouTube'].set_active.assert_called_with(False)
    assert '50 primeiros vídeos curtidos' in frame.status.call_args.args[0]


def test_youtube_results_keep_only_shorts_links():
    from youtube.search import normalize_youtube_results
    mixed = shorts(3) + [{'url': 'https://www.youtube.com/watch?v=abcdefghijk', 'description': 'long video'}]
    assert len(normalize_youtube_results(mixed)) == 3
    assert len(normalize_youtube_results(shorts(60), 500)) == 60
    assert len(normalize_youtube_results(shorts(60))) == 50


def test_background_library_uses_the_requested_platform():
    from ui.background_library import BackgroundLibrary
    with patch('ui.background_library.wx.Panel'), patch('ui.background_library.html2.WebView.New'), \
            patch('ui.background_library.WebViewClient') as client_class:
        BackgroundLibrary(Mock(), 'liked', 'https://www.youtube.com/playlist?list=LL', Mock(), Mock(), platform='YouTube')
    assert client_class.call_args.args[1] == 'YouTube'


def test_list_opens_with_a_short_batch_after_the_wait_when_the_library_is_sparse():
    import time as clock
    frame, worker = library_frame()
    frame._active_name = 'YouTube'
    frame.platform_data = {'YouTube': {}}
    frame.clients = {'YouTube': Mock()}
    worker = Mock(created=clock.monotonic() - 60)
    frame._library_worker = worker
    update(frame, worker, 4, name='YouTube', results=shorts(4))
    assert len(frame.platform_data['YouTube']['results']) == 4
    assert '4 primeiros vídeos curtidos' in frame.status.call_args.args[0]


def test_list_keeps_waiting_before_the_wait_is_over_even_with_some_results():
    import time as clock
    frame, _ = library_frame()
    worker = Mock(created=clock.monotonic())
    frame._library_worker = worker
    update(frame, worker, 4)
    frame.results_list.SetFocus.assert_not_called()


def test_list_never_opens_empty_before_the_library_finishes():
    import time as clock
    frame, _ = library_frame()
    worker = Mock(created=clock.monotonic() - 60)
    frame._library_worker = worker
    update(frame, worker, 0)
    frame.results_list.SetFocus.assert_not_called()


def list_frame(selection, count=5):
    frame = mock_frame()
    frame.current.return_value = True
    frame.clients = {'TikTok': Mock(pending=None, active=False)}
    frame.platform_data = {'TikTok': {'is_list_mode': False}}
    frame._results = tuple(SearchResult(**item) for item in make_results(count))
    frame.results_list.GetSelection.return_value = selection
    return frame


def test_alt_down_with_the_list_on_screen_opens_the_next_item():
    frame = list_frame(selection=1)
    MainFrame.dispatch(frame, 'next_video')
    frame.results_list.SetSelection.assert_called_once_with(2)
    frame.open_result.assert_called_once()


def test_alt_down_with_nothing_selected_opens_the_first_item():
    frame = list_frame(selection=wx.NOT_FOUND)
    MainFrame.dispatch(frame, 'next_video')
    frame.results_list.SetSelection.assert_called_once_with(0)


def test_alt_up_at_the_top_of_the_list_says_so_instead_of_failing():
    frame = list_frame(selection=0)
    MainFrame.dispatch(frame, 'previous_video')
    frame.open_result.assert_not_called()
    assert 'Início da lista' in frame.status.call_args.args[0]


def test_command_on_the_list_screen_explains_what_to_do():
    from ui.webview_client import WebViewClient as Client
    view = Mock()
    view.GetCurrentURL.return_value = 'https://www.tiktok.com/'
    client = Client(view, 'TikTok', Mock(), Mock())
    client.active = False
    callback = Mock()
    client.execute('read_author', None, callback)
    assert 'Nenhum vídeo aberto' in callback.call_args.args[0]['error']


def test_a_remembered_profile_shows_its_list_only_once_the_page_confirms_it():
    frame, worker = library_frame()
    frame.platform_data['TikTok']['library_guess'] = ANA
    update(frame, worker, 12)
    assert 'library' not in frame.platform_data['TikTok']
    frame.status.assert_not_called()
    MainFrame._result(frame, 'TikTok', 'own_profile', 'liked', {'ok': True, 'profile_url': ANA})
    frame._library_update.assert_called_once()
    assert frame._library_update.call_args.args[:3] == (worker, 'TikTok', 'liked')
    assert len(frame._library_update.call_args.args[3]) == 12


def test_another_account_clears_the_list_on_screen():
    frame = mock_frame()
    frame.platform_data['TikTok']['library_guess'] = ANA
    MainFrame._result(frame, 'TikTok', 'own_profile', 'liked', {'ok': True, 'profile_url': BIA})
    frame._reset_library_state.assert_called_once_with('TikTok')
    frame._start_library_worker.assert_called_once_with('TikTok', 'liked', BIA)


def test_a_guess_keeps_the_page_active_until_it_answers():
    frame = mock_frame()
    frame.platform_data['TikTok']['own_profile_url'] = ANA
    MainFrame._read_known_profile(frame, 'liked')
    frame._start_library_worker.assert_called_once_with('TikTok', 'liked', ANA, silence=False)
    with patch('ui.background_library.BackgroundLibrary'), patch('ui.app_frame.wx.CallAfter'):
        MainFrame._start_library_worker(frame, 'TikTok', 'liked', ANA, silence=False)
    frame.clients['TikTok'].set_active.assert_not_called()


def test_a_video_opened_from_a_tab_list_starts_at_the_description_not_the_tabs():
    frame = mock_frame()
    frame._results = (SearchResult(**make_results(1)[0]),)
    frame.results_list.GetSelection.return_value = 0
    frame._live_chat_open = False
    frame.player_focus_target = frame.player_tabs
    MainFrame.open_result(frame)
    assert frame.player_focus_target is frame.description_link
    frame.focus_controls.assert_called_once_with()


@pytest.mark.parametrize('kind, loading, message', [
    (None, False, 'Selecione um resultado da pesquisa.'),
    ('liked', True, 'A lista ainda está carregando.'),
    ('liked', False, 'A lista está vazia.'),
])
def test_enter_on_an_empty_list_says_why_nothing_opens(kind, loading, message):
    frame = mock_frame()
    frame._results, frame._list_kind, frame._search_loading = (), kind, loading
    frame.results_list.GetSelection.return_value = -1
    MainFrame.open_result(frame)
    frame.status.assert_called_once_with(message)


def reopen_frame(**data):
    frame = mock_frame()
    frame.clients['TikTok'].ready = True
    frame.platform_data['TikTok'].update(data)
    frame._live_chat_open = False
    frame.player_tabs.HasFocus.return_value = True
    return frame


def test_a_tab_shows_again_a_list_read_to_its_end_where_the_person_left_it():
    liked = tuple(SearchResult(**item) for item in make_results(3))
    frame = reopen_frame(library_lists={'liked': liked}, library_positions={'liked': 2})
    assert MainFrame._reopen_library(frame, 'liked') is True
    data = frame.platform_data['TikTok']
    assert data['results'] == liked and data['result_index'] == 2 and data['player_tab'] == 'liked'
    frame._cancel_library.assert_called_once_with()
    frame.clients['TikTok'].set_active.assert_called_once_with(False)
    frame._show_list_screen.assert_called_once_with('liked')
    frame._tab_news.assert_called_once_with('3 vídeos curtidos. Seta para baixo entra na lista.')


def test_the_list_still_being_read_comes_back_without_starting_over():
    liked = tuple(SearchResult(**item) for item in make_results(2))
    frame = reopen_frame(library='liked', results=liked)
    assert MainFrame._reopen_library(frame, 'liked') is True
    frame._cancel_library.assert_not_called()


def test_a_list_never_read_to_its_end_loads_again():
    frame = reopen_frame()
    assert MainFrame._reopen_library(frame, 'favorites') is False
    frame._show_list_screen.assert_not_called()


def test_a_finished_list_is_kept_and_a_confirmed_like_drops_it():
    frame, worker = library_frame()
    update(frame, worker, 12, finished=True)
    assert len(frame.platform_data['TikTok']['library_lists']['liked']) == 12
    MainFrame._result(frame, 'TikTok', 'toggle_like', None, {'ok': True, 'liked': True})
    assert 'library_lists' not in frame.platform_data['TikTok']


def test_choosing_a_video_remembers_where_the_person_is_in_that_list():
    frame = mock_frame()
    frame.platform_data['TikTok']['library'] = 'favorites'
    frame._results = ()
    frame.results_list.GetSelection.return_value = 4
    MainFrame._result_selected(frame, None)
    assert frame.platform_data['TikTok']['library_positions'] == {'favorites': 4}
