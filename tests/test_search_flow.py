from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import wx

from tiktok.search import SearchResult
from ui.app_frame import MainFrame, instagram_fallback_queries, merge_search_results
from ui.webview_client import PLATFORM_URLS, WebViewClient


def mock_frame():
    frame = Mock()
    frame._tiktok_follow_verification_active.return_value = False
    frame._return_tiktok_follow_verification.side_effect = (
        lambda message: MainFrame._return_tiktok_follow_verification(frame, message)
    )
    # A bare Mock is truthy for any auto-vivified attribute, which would trip
    # dispatch()'s auto-scroll safety net (it calls the real wx.CallLater,
    # needing a live wx.App) for every test that dispatches next/previous
    # video. Match MainFrame's real default instead.
    frame.auto_scroll_enabled = False
    return frame


def test_social_login_popup_keeps_its_link_to_the_platform_page():
    frame = mock_frame()
    event = Mock()
    event.GetURL.return_value = 'https://accounts.google.com/o/oauth2/auth'

    MainFrame.new_window(frame, event)
    # Skipping lets the WebView create the window, with window.opener.
    event.Skip.assert_called_once()
    frame._open_login_window.assert_not_called()
    event.GetEventObject().LoadURL.assert_not_called()

    MainFrame.new_window_features(frame, event)
    frame._open_login_window.assert_called_once_with(event.GetTargetWindowFeatures().GetChildWebView())


def test_non_https_popup_is_not_opened():
    frame = mock_frame()
    event = Mock()
    event.GetURL.return_value = 'mailto:help@example.com'

    MainFrame.new_window(frame, event)

    event.Skip.assert_not_called()
    frame._open_login_window.assert_not_called()
    frame.status.assert_called_once()


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_search_collection_is_not_dropped_by_automatic_refresh(platform):
    frame = mock_frame()
    frame._active_name = platform
    frame._closing_app = False
    frame._pending_page_focus = None
    view = Mock()
    view.GetCurrentURL.return_value = PLATFORM_URLS[platform]
    frame.current.return_value = view
    client = WebViewClient(view, platform, lambda: MainFrame.loaded(frame, platform), Mock())
    frame.clients = {platform: client}
    client.after_load = lambda: MainFrame.dispatch(frame, 'collect_search_results')
    def evaluate(view, script, callback):
        if script.endswith('Boolean(window.__accessibleIsReady?.())'):
            callback(True, None)
        else:
            callback({'ok': True, 'results': []}, None)
    with patch('ui.webview_client.webview_native.evaluate', side_effect=evaluate), \
         patch('ui.webview_client.wx.CallAfter', side_effect=lambda fn: fn()), \
         patch('ui.webview_client.wx.CallLater'), patch('ui.app_frame.wx.Window.FindFocus', return_value=None):
        client._loaded(Mock())
    frame.dispatch.assert_not_called()  # No refresh_info stealing the command slot.
    frame._result.assert_called_once_with(platform, 'collect_search_results', None, {'ok': True, 'results': []})


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_result_player_list_and_feed_round_trip(platform):
    if platform == 'TikTok':
        results = (SearchResult('https://www.tiktok.com/@a/video/1', '@a', 'First'),
                   SearchResult('https://www.tiktok.com/@b/video/2', '@b', 'Second'))
    elif platform == 'Instagram':
        results = (SearchResult('https://www.instagram.com/reel/A/', 'A', 'First'),
                   SearchResult('https://www.instagram.com/reel/B/', 'B', 'Second'))
    else:
        results = (SearchResult('https://www.youtube.com/shorts/AbCdEfGhI_1', 'YouTube', 'First'),
                   SearchResult('https://www.youtube.com/shorts/AbCdEfGhI_2', 'YouTube', 'Second'))
    frame = mock_frame()
    frame._active_name = platform
    frame._results = results
    frame.platform_data = {platform: {'results': results}}
    client = Mock(pending=None)
    frame.clients = {platform: client}
    frame.results_list.GetSelection.return_value = 1
    MainFrame.open_result(frame)
    assert frame.platform_data[platform]['result_index'] == 1
    assert frame.platform_data[platform]['refresh_after_play'] is True
    assert client.open_video.call_args.args[0] == results[1].url
    # The Player page (or the hidden one standing for it) is shown by focus_controls.
    assert frame.focus_controls.call_count == 1
    client.open_video.call_args.args[1]()
    frame.dispatch.assert_called_with('play')
    MainFrame.return_to_results(frame)
    client.set_active.assert_called_with(False)
    frame._show_list_screen.assert_called_with(None)
    frame.results_list.SetFocus.assert_called_once()
    MainFrame.home(frame)
    client.set_active.assert_called_with(True)
    client.navigate.assert_called_with(PLATFORM_URLS[platform])
    assert frame.focus_controls.call_count == 2
    assert frame.platform_data[platform]['result_index'] == 1


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_list_video_refreshes_its_own_details_after_playback_starts(platform):
    frame = Mock()
    frame._active_name = platform
    frame.platform_data = {platform: {'refresh_after_play': True}}

    MainFrame._result(frame, platform, 'play', None, {'ok': True, 'paused': False})

    assert 'refresh_after_play' not in frame.platform_data[platform]
    frame.dispatch.assert_called_once_with('refresh_info')


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_player_updates_do_not_reset_selected_search_result(platform):
    results = (SearchResult('a', 'a', 'a'), SearchResult('b', 'b', 'b'))
    frame = Mock()
    frame._active_name = platform
    frame._results = results
    frame.platform_data = {platform: {'results': results, 'result_index': 1}}
    MainFrame._restore_fields(frame)
    frame.results_list.Set.assert_not_called()
    frame.results_list.SetSelection.assert_called_once_with(1)


def test_more_search_results_are_appended_without_reordering_existing_items():
    first = SearchResult('https://www.tiktok.com/@a/video/1', '@a', 'Primeiro')
    second = SearchResult('https://www.tiktok.com/@b/video/2', '@b', 'Segundo')
    third = SearchResult('https://www.tiktok.com/@c/video/3', '@c', 'Terceiro')

    assert merge_search_results((first, second), (second, third)) == (first, second, third)


@pytest.mark.parametrize(('platform', 'search_url'), [
    ('TikTok', 'https://www.tiktok.com/search/video?q=gatos'),
    ('Instagram', 'https://www.instagram.com/explore/search/keyword/?q=gatos'),
    ('YouTube', 'https://www.youtube.com/results?search_query=gatos&sp=EgIYAQ%253D%253D'),
])
def test_load_more_reads_another_batch_of_the_saved_query(platform, search_url):
    first = SearchResult('https://example.com/1', 'creator', 'Primeiro')
    frame = mock_frame()
    frame._active_name = platform
    frame.platform_data = {platform: {'results': (first,), 'is_list_mode': True, 'search_url': search_url}}
    client = Mock(pending=None)
    frame.clients = {platform: client}
    # The page of the last search was closed: a new one starts after the list.
    frame._library_worker = None

    MainFrame.load_more_results(frame)

    assert frame.platform_data[platform]['results'] == (first,)
    frame._start_search_worker.assert_called_once_with(platform, search_url, 151, 1)
    client.navigate.assert_not_called()
    frame._set_search_loading.assert_called_once_with(True)


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_return_to_feed_invalidates_a_pending_command_and_late_response(platform):
    view = Mock()
    view.GetCurrentURL.return_value = PLATFORM_URLS[platform]
    client = WebViewClient(view, platform, Mock(), Mock())
    callback = Mock()
    with patch('ui.webview_client.wx.CallLater'), patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client.execute('collect_search_results', None, callback)
        complete = evaluate.call_args.args[2]
        client.navigate(PLATFORM_URLS[platform])
        assert client.pending is None
        assert not client.ready
        complete({'ok': True, 'results': [{'url': 'stale'}]}, None)
    callback.assert_called_once()
    assert callback.call_args.args[0]['ok'] is False
    view.LoadURL.assert_called_once_with(PLATFORM_URLS[platform])


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_list_mode_navigation_intercepts_next_and_previous_video(platform):
    frame = mock_frame()
    frame._active_name = platform
    frame._results = ['first', 'second', 'third']
    frame.platform_data = {platform: {'is_list_mode': True, 'result_index': 1}}
    client = Mock(pending=False)
    frame.clients = {platform: client}
    frame.results_list.GetSelection.return_value = 1
    
    # Test next_video
    MainFrame.dispatch(frame, 'next_video')
    frame.results_list.SetSelection.assert_called_once_with(2)
    frame.open_result.assert_called_once()
    client.execute.assert_not_called()
    
    # Reset mocks
    frame.results_list.SetSelection.reset_mock()
    frame.open_result.reset_mock()
    frame.results_list.GetSelection.return_value = 1
    
    # Test previous_video
    MainFrame.dispatch(frame, 'previous_video')
    frame.results_list.SetSelection.assert_called_once_with(0)
    frame.open_result.assert_called_once()
    client.execute.assert_not_called()


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_pending_command_queues_play_pause_instead_of_dropping_it(platform):
    # next/previous already got queued to run once the pending command
    # settles. toggle_playback/play (what the media-key play/pause hotkey
    # dispatches) did not, and was silently dropped instead -- easy to miss
    # while away from the screen, since next/previous can take several
    # seconds to settle (or time out) while the window is backgrounded.
    frame = mock_frame()
    frame._active_name = platform
    frame.platform_data = {platform: {}}
    client = Mock(pending=True)
    frame.clients = {platform: client}

    MainFrame.dispatch(frame, 'toggle_playback')

    assert frame.platform_data[platform]['queued_navigation'] == 'toggle_playback'
    client.execute.assert_not_called()


def test_escape_returns_to_feed_from_search_tab():
    frame = Mock()
    frame.activities.GetSelection.return_value = 2
    event = Mock()
    event.GetKeyCode.return_value = wx.WXK_ESCAPE
    
    MainFrame._plain_shortcuts(frame, event)
    frame._set_search_loading.assert_called_once_with(False)
    frame.home.assert_called_once()


@pytest.mark.parametrize(('platform', 'profile_url'), [
    ('TikTok', 'https://www.tiktok.com/@user'),
    ('Instagram', 'https://www.instagram.com/user/reels/'),
    ('YouTube', 'https://www.youtube.com/@user/shorts'),
])
def test_open_profile_lists_its_videos_on_a_hidden_page_without_playing_one(platform, profile_url):
    frame = mock_frame()
    frame._active_name = platform
    frame.platform_data = {platform: {'profile_url': profile_url, 'library': 'liked', 'player_tab': 'liked'}}
    client = Mock(pending=False)
    frame.clients = {platform: client}
    frame.current.return_value = True

    MainFrame.dispatch(frame, 'open_profile')

    # Read like a search: the player page stays where it was and nothing opens by itself.
    client.navigate.assert_not_called()
    client.set_active.assert_called_once_with(False)
    frame._start_search_worker.assert_called_once_with(platform, profile_url)
    frame._show_list_screen.assert_called_once_with()
    frame.results_list.SetFocus.assert_called_once_with()
    frame._set_search_loading.assert_called_once_with(True)
    frame.open_result.assert_not_called()
    data = frame.platform_data[platform]
    assert data['profile_list'] is True
    assert data['search_url'] == profile_url
    assert data['is_list_mode'] is False
    assert 'library' not in data and 'player_tab' not in data


def test_open_profile_reads_the_visible_page_when_no_hidden_one_opens():
    frame = mock_frame()
    frame._active_name = 'TikTok'
    frame.platform_data = {'TikTok': {'profile_url': 'https://www.tiktok.com/@user'}}
    frame.clients = {'TikTok': Mock(pending=False)}
    frame.current.return_value = True
    frame._start_search_worker.return_value = False

    MainFrame.dispatch(frame, 'open_profile')

    frame._search_on_page.assert_called_once_with('TikTok', 'https://www.tiktok.com/@user')


def test_a_profile_read_on_the_visible_page_scrolls_its_whole_grid():
    frame = mock_frame()
    frame._active_name = 'TikTok'
    frame.platform_data = {'TikTok': {'profile_list': True}}
    client = Mock()
    frame.clients = {'TikTok': client}

    MainFrame._search_on_page(frame, 'TikTok', 'https://www.tiktok.com/@user')
    client.navigate.call_args.args[1]()

    frame.dispatch.assert_called_once_with('collect_search_results', 'profile')


def test_follow_verification_uses_auxiliary_page_without_touching_player():
    frame = mock_frame()
    frame._active_name = 'TikTok'
    frame.platform_data = {'TikTok': {}}
    frame.clients = {'TikTok': Mock()}
    with patch('ui.background_follow.BackgroundFollow') as worker:
        assert MainFrame._start_tiktok_follow_verification(frame, 'toggle_follow', {
            'author': '@ana', 'profile_url': 'https://www.tiktok.com/@ana',
            'follow_click_sent': True,
        })
    worker.return_value.start.assert_called_once()
    assert worker.call_args.args[1:3] == ('https://www.tiktok.com/@ana', False)
    frame.clients['TikTok'].navigate.assert_not_called()
    frame.status.assert_not_called()
    frame.focus_controls.assert_not_called()


def test_unknown_feed_button_reads_state_before_clicking_the_feed():
    frame = mock_frame()
    frame._active_name = 'TikTok'
    frame.platform_data = {'TikTok': {}}
    frame.clients = {'TikTok': Mock()}
    with patch('ui.background_follow.BackgroundFollow') as worker:
        assert MainFrame._start_tiktok_follow_verification(frame, 'toggle_follow', {
            'author': '@ana', 'profile_url': 'https://www.tiktok.com/@ana',
            'follow_click_sent': False,
        })

    assert worker.call_args.args[1:3] == ('https://www.tiktok.com/@ana', False)


def test_verified_state_retries_the_feed_click():
    frame = mock_frame()
    frame._closing_app = False
    worker = Mock()
    client = Mock(pending=None)
    frame.clients = {'TikTok': client}
    frame.platform_data = {'TikTok': {'link': 'https://www.tiktok.com/@ana/video/1', 'follow_verification': {
        'toggle': True, 'author': '@ana', 'worker': worker, 'read_for_feed_click': True,
        'link': 'https://www.tiktok.com/@ana/video/1', 'profile_url': 'https://www.tiktok.com/@ana',
    }}}

    MainFrame._finish_tiktok_follow_verification(frame, {'ok': True, 'state': False})

    client.execute.assert_called_once()
    assert client.execute.call_args.args[:2] == ('toggle_follow', {
        'known_follow_state': False, 'profile_url': 'https://www.tiktok.com/@ana'})


def test_a_state_read_for_another_video_does_not_click():
    frame = mock_frame()
    frame._closing_app = False
    client = Mock(pending=None)
    frame.clients = {'TikTok': client}
    frame.platform_data = {'TikTok': {'link': 'https://www.tiktok.com/@bia/video/2', 'follow_verification': {
        'toggle': True, 'author': '@ana', 'worker': Mock(), 'read_for_feed_click': True,
        'link': 'https://www.tiktok.com/@ana/video/1', 'profile_url': 'https://www.tiktok.com/@ana',
    }}}

    MainFrame._finish_tiktok_follow_verification(frame, {'ok': True, 'state': False})

    client.execute.assert_not_called()
    frame.status.assert_called_once_with('O vídeo mudou. Escolha Seguir de novo no vídeo atual.')
    assert 'following' not in frame.platform_data['TikTok']


def test_profile_follow_announces_that_the_change_is_in_progress():
    frame = Mock()
    frame._active_name = 'TikTok'
    frame._closing_app = False
    frame.platform_data = {'TikTok': {}}
    frame._restore_fields = Mock()
    frame._start_tiktok_follow_verification.return_value = True
    result = {
        'ok': True, 'author': '@ana', 'profile_url': 'https://www.tiktok.com/@ana',
        'follow_click_sent': False,
    }

    MainFrame._result(frame, 'TikTok', 'toggle_follow', None, result)

    frame.status.assert_called_once_with('Um momento, alterando o seguimento de @ana.')


def test_the_click_after_the_profile_read_is_not_announced_twice_and_forgets_the_old_state():
    frame = Mock()
    frame._active_name = 'TikTok'
    frame._closing_app = False
    frame.platform_data = {'TikTok': {'following': False}}
    frame._restore_fields = Mock()
    frame._start_tiktok_follow_verification.return_value = True
    result = {'ok': True, 'author': '@ana', 'profile_url': 'https://www.tiktok.com/@ana',
              'follow_click_sent': True, 'expected_state': True, 'follow_continued': True}

    MainFrame._result(frame, 'TikTok', 'toggle_follow', None, result)

    frame.status.assert_not_called()
    assert 'following' not in frame.platform_data['TikTok']


def test_tiktok_follow_shortcut_stays_in_player():
    frame = mock_frame()
    frame._active_name = 'TikTok'
    frame.platform_data = {'TikTok': {}}
    client = Mock(pending=None)
    frame.clients = {'TikTok': client}
    with patch('ui.app_frame.wx.Window.FindFocus', return_value=None):
        MainFrame.dispatch(frame, 'toggle_follow')
    assert client.execute.call_args.args[:2] == ('toggle_follow', None)
    client.navigate.assert_not_called()


@pytest.mark.parametrize(('toggle', 'state', 'message'), [
    (False, True, 'Você segue @ana.'),
    (False, False, 'Você não segue @ana.'),
    (True, True, 'Você começou a seguir @ana.'),
    (True, False, 'Você deixou de seguir @ana.'),
    (True, None, 'Não foi possível confirmar o estado de seguimento.'),
])
def test_background_follow_reports_once_and_keeps_player(toggle, state, message):
    frame = mock_frame()
    frame._closing_app = False
    worker = Mock()
    frame.platform_data = {'TikTok': {'follow_verification': {
        'toggle': toggle, 'expected_state': state, 'author': '@ana', 'worker': worker,
    }}}
    frame.clients = {'TikTok': Mock()}
    MainFrame._finish_tiktok_follow_verification(frame, {'ok': True, 'state': state})
    MainFrame._finish_tiktok_follow_verification(frame, {'ok': True, 'state': state})
    worker.close.assert_called_once()
    frame.status.assert_called_once_with(message)
    assert frame.platform_data['TikTok']['last_follow_message'] == message
    frame.clients['TikTok'].navigate.assert_not_called()


def test_read_author_does_not_start_follow_verification():
    frame = Mock()
    frame._active_name = 'TikTok'
    frame.platform_data = {'TikTok': {}}
    result = {
        'ok': True,
        'author': '@ana',
        'profile_url': 'https://www.tiktok.com/@ana',
        'link': 'https://www.tiktok.com/@ana/video/123',
        'follow_state': None,
        'needs_profile_follow': True,
    }

    MainFrame._result(frame, 'TikTok', 'read_author', None, result)

    assert frame.platform_data['TikTok']['author'] == '@ana'
    frame._start_tiktok_follow_verification.assert_not_called()
    frame.status.assert_called_once_with('Autor: @ana')


def test_known_feed_follow_state_announces_author_without_profile_query():
    frame = Mock()
    frame._active_name = 'TikTok'
    frame._closing_app = False
    frame.platform_data = {'TikTok': {}}
    frame._restore_fields = Mock()
    result = {
        'ok': True,
        'author': '@ana',
        'profile_url': 'https://www.tiktok.com/@ana',
        'follow_state': True,
        'needs_profile_follow': False,
    }

    MainFrame._result(frame, 'TikTok', 'read_author', None, result)

    frame.status.assert_called_once_with('Autor: @ana')
    frame._start_tiktok_follow_verification.assert_not_called()


def test_follow_status_starts_a_background_query_without_clicking():
    frame = Mock()
    frame._active_name = 'TikTok'
    frame.platform_data = {'TikTok': {}}
    frame._start_tiktok_follow_verification.return_value = True
    result = {
        'ok': True, 'author': '@ana', 'profile_url': 'https://www.tiktok.com/@ana',
    }

    MainFrame._result(frame, 'TikTok', 'read_follow_status', None, result)

    frame._start_tiktok_follow_verification.assert_called_once_with('read_follow_status', result)
    frame.status.assert_called_once_with('Um momento, consultando se você segue.')


def test_follow_status_reports_the_verified_state():
    frame = mock_frame()
    frame._closing_app = False
    frame.platform_data = {'TikTok': {'follow_verification': {
        'toggle': False, 'status_only': True, 'author': '@ana', 'worker': Mock(),
    }}}

    MainFrame._finish_tiktok_follow_verification(frame, {'ok': True, 'state': True})

    frame.status.assert_called_once_with('Você segue @ana.')


@pytest.mark.parametrize('link, remembered', [('https://www.tiktok.com/@ana/video/1', True),
                                              ('https://www.tiktok.com/@bia/video/2', False)])
def test_a_confirmed_follow_state_names_the_menu_item_of_that_video_only(link, remembered):
    frame = mock_frame()
    frame._closing_app = False
    frame.platform_data = {'TikTok': {'link': link, 'follow_verification': {
        'toggle': True, 'expected_state': False, 'author': '@ana', 'worker': Mock(),
        'link': 'https://www.tiktok.com/@ana/video/1',
    }}}
    MainFrame._finish_tiktok_follow_verification(frame, {'ok': True, 'state': False})
    frame.status.assert_called_once_with('Você deixou de seguir @ana.')
    assert ('following' in frame.platform_data['TikTok']) is remembered
    if remembered:
        assert frame.platform_data['TikTok']['following'] is False


def test_visible_follow_click_is_not_success_when_profile_disagrees():
    frame = mock_frame()
    frame._closing_app = False
    frame.platform_data = {'TikTok': {'follow_verification': {
        'toggle': True, 'expected_state': True, 'author': '@ana', 'worker': Mock(),
    }}}
    MainFrame._finish_tiktok_follow_verification(frame, {'ok': True, 'state': False})
    frame.status.assert_called_once_with('O TikTok não confirmou a alteração de seguimento de @ana.')


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_profile_collection_opens_the_list_in_the_profile_order_without_playing(platform):
    url_map = {
        'TikTok': ('https://www.tiktok.com/@user/video/1', 'https://www.tiktok.com/@user/video/2'),
        'Instagram': ('https://www.instagram.com/reel/1/', 'https://www.instagram.com/reel/2/'),
        'YouTube': ('https://www.youtube.com/shorts/11111111111', 'https://www.youtube.com/shorts/22222222222'),
    }
    first = SearchResult(url_map[platform][0], '@user', 'Fixado')
    second = SearchResult(url_map[platform][1], '@user', 'Mais novo depois do fixado')
    frame = Mock()
    frame._active_name = platform
    frame._results = (first, second)
    frame.platform_data = {platform: {'profile_list': True, 'results': ()}}
    frame.clients = {platform: Mock()}

    with patch('ui.app_frame.play_sound'):
        MainFrame._result(frame, platform, 'collect_search_results', None, {
            'ok': True,
            'results': [
                {'url': first.url, 'author': first.author, 'description': first.description},
                {'url': second.url, 'author': second.author, 'description': second.description},
            ],
        })

    assert frame.platform_data[platform]['results'] == (first, second)
    assert frame.platform_data[platform].get('is_list_mode') is not True
    frame.open_result.assert_not_called()
    frame._show_list_screen.assert_called_once_with()
    frame.results_list.SetFocus.assert_called_once_with()
    frame.status.assert_called_once_with(
        'Vídeos do perfil carregados. 2 vídeos. Use as setas para escolher e Enter para abrir.')


def test_an_empty_profile_says_so_and_keeps_the_page_for_a_login():
    frame = Mock()
    frame._active_name = 'TikTok'
    frame._results = ()
    frame.platform_data = {'TikTok': {'profile_list': True, 'results': ()}}
    frame.clients = {'TikTok': Mock()}

    MainFrame._result(frame, 'TikTok', 'collect_search_results', None, {'ok': True, 'results': []})

    frame.clients['TikTok'].set_active.assert_not_called()
    frame._focus_query.assert_called_once_with()
    frame.status.assert_called_once_with(
        'Nenhum vídeo foi encontrado neste perfil. Verifique se a plataforma pede login (F6).')


def test_instagram_fallback_queries_prefer_shorter_meaningful_terms():
    assert instagram_fallback_queries('Zé trovão e marruá essa é linda demais') == (
        'Zé trovão', 'Zé trovão marruá', 'linda demais',
    )


def test_instagram_fallback_navigates_to_the_next_shorter_query():
    frame = Mock()
    frame._active_name = 'Instagram'
    frame.platform_data = {'Instagram': {}}
    frame.clients = {'Instagram': Mock()}
    data = {'instagram_search_fallbacks': ['Zé trovão']}

    assert MainFrame._try_instagram_search_fallback(frame, data) is True
    assert data['instagram_search_fallbacks'] == []
    assert frame.clients['Instagram'].navigate.call_args.args[0].endswith('q=Z%C3%A9+trov%C3%A3o')
    frame.status.assert_called_once_with('Não houve resultado para a frase inteira. Tentando no Instagram: Zé trovão.')


def test_youtube_search_uses_the_shorts_only_filter():
    frame = mock_frame()
    frame._active_name = 'YouTube'
    frame.query_field.GetValue.return_value = 'curiosidade histórica'
    frame.current.return_value = True
    frame.clients = {'YouTube': Mock(pending=None)}
    frame.platform_data = {'YouTube': {}}

    MainFrame.search(frame)

    url = frame._start_search_worker.call_args.args[1]
    assert url == 'https://www.youtube.com/results?search_query=curiosidade+hist%C3%B3rica&sp=EgIYAQ%253D%253D'


def test_kwai_search_opens_the_discover_page_for_the_query():
    frame = mock_frame()
    frame._active_name = 'Kwai'
    frame.query_field.GetValue.return_value = 'pão de queijo/fácil'
    frame.current.return_value = True
    frame.clients = {'Kwai': Mock(pending=None)}
    frame.platform_data = {'Kwai': {}}

    MainFrame.search(frame)

    url = frame._start_search_worker.call_args.args[1]
    assert url == 'https://www.kwai.com/discover/p%C3%A3o%20de%20queijo%2Ff%C3%A1cil'
    assert frame.platform_data['Kwai']['search_url'] == url


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube', 'Kwai'])
def test_new_search_is_no_longer_a_profile_list(platform):
    frame = mock_frame()
    frame._active_name = platform
    frame.query_field.GetValue.return_value = 'gatos'
    frame.current.return_value = True
    frame.clients = {platform: Mock(pending=None)}
    frame.platform_data = {platform: {'profile_list': True}}

    MainFrame.search(frame)

    assert 'profile_list' not in frame.platform_data[platform]


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_platform_error_forgets_a_profile_that_listed_nothing(platform):
    frame = Mock(_active_name=platform)
    frame.platform_data = {platform: {'profile_list': True}}

    MainFrame._platform_error(frame, platform, 'falhou')

    assert 'profile_list' not in frame.platform_data[platform]


def test_platform_error_on_a_video_keeps_the_profile_list_it_came_from():
    frame = Mock(_active_name='TikTok')
    frame.platform_data = {'TikTok': {'profile_list': True, 'results': (Mock(),)}}

    MainFrame._platform_error(frame, 'TikTok', 'falhou')

    assert frame.platform_data['TikTok']['profile_list'] is True

