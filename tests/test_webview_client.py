from unittest.mock import Mock, patch
import json

import pytest

from ui.webview_client import ACTIONS, INSTAGRAM_UNAVAILABLE_SCRIPT, WebViewClient, is_tiktok_live_url


def make_client(platform='TikTok'):
    view = Mock()
    urls = {
        'TikTok': 'https://www.tiktok.com/',
        'Instagram': 'https://www.instagram.com/reels/',
        'YouTube': 'https://www.youtube.com/shorts/',
    }
    view.GetCurrentURL.return_value = urls[platform]
    return WebViewClient(view, platform, Mock(), Mock())


def test_background_silence_and_focus_are_installed_before_first_navigation():
    view = Mock()
    client = WebViewClient(view, 'TikTok', Mock(), Mock(), prelude='/* SILENT */',
                           before_load=lambda: view.SetCanFocus(False))
    client.initialize()
    calls = [call[0] for call in view.mock_calls]
    assert calls.index('SetCanFocus') < calls.index('LoadURL')
    assert calls.index('AddUserScript') < calls.index('LoadURL')
    assert view.AddUserScript.call_args.args[0].startswith('/* SILENT */')


def test_failed_silence_installation_does_not_load_auxiliary_profile():
    view = Mock()
    view.AddUserScript.return_value = False
    failed = Mock()
    client = WebViewClient(view, 'TikTok', Mock(), failed, prelude='/* SILENT */')
    client.initialize()
    view.LoadURL.assert_not_called()
    failed.assert_called_once()


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_unnamed_child_navigation_does_not_disable_controls(platform):
    client = make_client(platform)
    client.ready = True
    pending = {'callback': Mock(), 'timer': Mock()}
    client.pending = pending
    event = Mock()
    event.GetTarget.return_value = ''
    event.IsTargetMainFrame.return_value = False
    client._navigating(event)
    assert client.ready
    assert client.pending is pending
    assert client.generation == 0


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_main_navigation_cancels_pending_command(platform):
    client = make_client(platform)
    callback = Mock()
    client.pending = {'callback': callback, 'timer': Mock()}
    event = Mock()
    event.IsTargetMainFrame.return_value = True
    with patch('ui.webview_client.wx.CallAfter') as deferred:
        client._navigating(event)
    callback.assert_not_called()
    assert client.generation == 1
    assert client.pending is None
    deferred.call_args.args[0]()
    assert callback.call_args.args[0]['ok'] is False


def test_follow_click_diagnostic_is_logged_without_labels_or_text():
    client = make_client()
    client.view.GetClientSize.return_value = (800, 600)
    client.pending = {'token': 'token', 'clicks': set(), 'action': 'toggle_follow'}
    event = Mock()
    event.GetURL.return_value = 'https://www.tiktok.com/'
    event.GetString.return_value = json.dumps({
        'type': 'click', 'token': 'token', 'id': 1, 'x': 100, 'y': 200,
        'follow_diagnostic': {
            'target': {'tag': 'button', 'data_e2e': 'feed-follow'},
            'hit': {'tag': 'svg'}, 'hit_inside_target': True,
            'path': [{'tag': 'svg'}, {'tag': 'button', 'data_e2e': 'feed-follow'}],
        },
    })

    with patch('ui.webview_client.webview_native.click') as click, \
         patch('ui.webview_client.logger.info') as logged:
        client._message(event)

    logged.assert_called_once()
    click.assert_called_once()


def test_key_message_dispatches_native_key_press_during_navigation():
    client = make_client()
    client.pending = {'token': 'token', 'clicks': set(), 'action': 'next'}
    event = Mock()
    event.GetURL.return_value = 'https://www.tiktok.com/'
    event.GetString.return_value = json.dumps({
        'type': 'key', 'token': 'token', 'id': 1, 'key': 'ArrowDown',
    })

    with patch('ui.webview_client.webview_native.key_press') as key_press:
        client._message(event)

    key_press.assert_called_once()
    assert key_press.call_args.args[1] == 'ArrowDown'


@pytest.mark.parametrize('action', ('toggle', 'toggle_like', 'author'))
def test_key_message_is_ignored_outside_navigation_commands(action):
    client = make_client()
    client.pending = {'token': 'token', 'clicks': set(), 'action': action}
    event = Mock()
    event.GetURL.return_value = 'https://www.tiktok.com/'
    event.GetString.return_value = json.dumps({
        'type': 'key', 'token': 'token', 'id': 1, 'key': 'ArrowDown',
    })

    with patch('ui.webview_client.webview_native.key_press') as key_press:
        client._message(event)

    key_press.assert_not_called()


@pytest.mark.parametrize('action, limit', [('comments', 4), ('toggle_like', 4), ('post_comment', 7)])
def test_clicks_of_one_command_are_limited(action, limit):
    client = make_client()
    client.view.GetClientSize.return_value = (800, 600)
    client.pending = {'token': 'token', 'clicks': set(), 'action': action}

    with patch('ui.webview_client.webview_native.click') as click:
        for identifier in range(1, 12):
            event = Mock()
            event.GetURL.return_value = 'https://www.tiktok.com/'
            event.GetString.return_value = json.dumps({
                'type': 'click', 'token': 'token', 'id': identifier, 'x': 10, 'y': 10,
            })
            client._message(event)

    assert click.call_count == limit


def test_key_message_rejects_keys_outside_the_arrow_allowlist():
    client = make_client()
    client.pending = {'token': 'token', 'clicks': set(), 'action': 'next'}
    event = Mock()
    event.GetURL.return_value = 'https://www.tiktok.com/'
    event.GetString.return_value = json.dumps({
        'type': 'key', 'token': 'token', 'id': 1, 'key': 'Enter',
    })

    with patch('ui.webview_client.webview_native.key_press') as key_press:
        client._message(event)

    key_press.assert_not_called()


def test_checked_navigation_cancels_callback_on_a_different_profile():
    client = make_client()
    loaded = Mock()
    unexpected = Mock()
    expected = 'https://www.tiktok.com/@ana'
    client.navigate(expected, loaded, expected_url=expected, on_unexpected=unexpected)
    event = Mock()
    event.IsTargetMainFrame.return_value = True
    event.GetURL.return_value = 'https://www.tiktok.com/@outra'

    with patch('ui.webview_client.wx.CallAfter', side_effect=lambda callback, *args: callback(*args)):
        client._navigating(event)

    loaded.assert_not_called()
    unexpected.assert_called_once_with('https://www.tiktok.com/@outra')
    assert client.after_load is None
    assert client._retry_url is None


@pytest.mark.parametrize(('platform', 'url'), [
    ('TikTok', 'https://www.tiktok.com/@ana/video/123'),
    ('Instagram', 'https://www.instagram.com/reel/ABC123/'),
    ('YouTube', 'https://www.youtube.com/shorts/AbCdEfGhI_j'),
])
def test_failed_result_navigation_retries_once_before_reporting_an_error(platform, url):
    client = make_client(platform)
    after_load = Mock()
    client.navigate(url, after_load)
    client.view.LoadURL.reset_mock()
    event = Mock()
    event.GetTarget.return_value = ''

    with patch('ui.webview_client.wx.CallLater', side_effect=lambda _delay, callback: callback()):
        client._error(event)

    client.view.LoadURL.assert_called_once_with(url)
    assert client.after_load is after_load
    client.on_error.assert_not_called()


def test_second_failed_result_navigation_reports_the_platform_error():
    client = make_client()
    client.navigate('https://www.tiktok.com/@ana/video/123')
    client._retry_attempted = True
    event = Mock()
    event.GetTarget.return_value = ''

    client._error(event)

    client.on_error.assert_called_once_with(
        'O TikTok continua recusando abrir este vídeo. Isso costuma passar em um minuto; '
        'tente de novo depois ou abra outro.')


def test_second_failed_page_navigation_reports_the_generic_error():
    client = make_client('Instagram')
    client.navigate('https://www.instagram.com/reel/ABC123/')
    client._retry_attempted = True
    event = Mock()
    event.GetTarget.return_value = ''

    client._error(event)

    client.on_error.assert_called_once_with('A plataforma recusou carregar esta página. Tente outro resultado ou recarregue.')


@pytest.mark.parametrize(('platform', 'url', 'delay', 'notice'), [
    # TikTok refuses its video pages for tens of seconds: an immediate retry would land inside it.
    ('TikTok', 'https://www.tiktok.com/@ana/video/123', 20000, True),
    ('TikTok', 'https://www.tiktok.com/@ana', 1200, False),
    ('Instagram', 'https://www.instagram.com/reel/ABC123/', 1200, False),
])
def test_a_refused_tiktok_video_is_retried_after_the_refusal_passes(platform, url, delay, notice):
    client = make_client(platform)
    client.on_notice = Mock()
    client.navigate(url)
    event = Mock()
    event.GetTarget.return_value = ''

    with patch('ui.webview_client.wx.CallLater') as later:
        client._error(event)

    assert later.call_args.args[0] == delay
    if notice:
        client.on_notice.assert_called_once_with('O TikTok recusou abrir o vídeo agora. Tentando de novo em 20 segundos.')
    else:
        client.on_notice.assert_not_called()


def ready_tiktok(url='https://www.tiktok.com/foryou'):
    client = make_client()
    client.view.GetCurrentURL.return_value = url
    client.ready = True
    return client


def test_a_video_opens_inside_the_loaded_page_without_loading_its_address():
    client = ready_tiktok()
    after_load = Mock()
    url = 'https://www.tiktok.com/@ana/video/123'
    with patch('ui.webview_client.wx.CallLater'), patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client.open_video(url, after_load)
        assert '"open_video", "https://www.tiktok.com/@ana/video/123"' in evaluate.call_args.args[1]
        evaluate.call_args.args[2]({'ok': True, 'opened': True}, None)
    after_load.assert_called_once_with()
    client.view.LoadURL.assert_not_called()


@pytest.mark.parametrize('answer', [{'ok': True, 'opened': False}, {'ok': False, 'error': 'falhou'}])
def test_a_video_the_page_did_not_draw_is_loaded_by_its_address(answer):
    client = ready_tiktok()
    after_load = Mock()
    url = 'https://www.tiktok.com/@ana/video/123'
    with patch('ui.webview_client.wx.CallLater'), patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client.open_video(url, after_load)
        evaluate.call_args.args[2](answer, None)
    client.view.LoadURL.assert_called_once_with(url)
    assert client.after_load is after_load
    after_load.assert_not_called()


def test_a_page_not_ready_loads_the_video_address_at_once():
    client = make_client()
    after_load = Mock()
    url = 'https://www.tiktok.com/@ana/video/123'
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client.open_video(url, after_load)
    evaluate.assert_not_called()
    client.view.LoadURL.assert_called_once_with(url)


def test_other_networks_still_load_the_video_address():
    client = make_client('Instagram')
    client.ready = True
    url = 'https://www.instagram.com/reel/ABC123/'
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client.open_video(url)
    evaluate.assert_not_called()
    client.view.LoadURL.assert_called_once_with(url)


def test_a_document_that_replaces_the_page_while_opening_still_starts_the_video():
    client = ready_tiktok()
    after_load = Mock()
    url = 'https://www.tiktok.com/@ana/video/123'
    with patch('ui.webview_client.wx.CallLater'), patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client.open_video(url, after_load)
        # TikTok itself loads the video as a new document meanwhile, which ends the command.
        pending, client.pending = client.pending, None
        client.generation += 1
        pending['callback']({'ok': False, 'error': 'A página mudou.'})
    client.view.LoadURL.assert_not_called()
    assert client.after_load is after_load


def test_late_load_error_does_not_cancel_a_command_on_a_ready_page():
    client = make_client()
    client.view.GetCurrentURL.return_value = 'https://www.tiktok.com/@ana'
    client.ready = True
    callback = Mock()
    client.pending = {'callback': callback, 'timer': Mock(), 'token': 'token'}
    client._retry_url = 'https://www.tiktok.com/@ana'
    event = Mock()
    event.GetTarget.return_value = ''

    with patch('ui.webview_client.wx.CallLater') as call_later:
        client._error(event)

    assert client.pending is not None
    callback.assert_not_called()
    call_later.assert_not_called()
    client.on_error.assert_not_called()


def test_loaded_event_waits_for_the_checked_destination_url():
    client = make_client()
    expected = 'https://www.tiktok.com/@ana/video/123'
    callback = Mock()
    client.after_load = callback
    client._after_load_expected_url = expected
    client.view.GetCurrentURL.return_value = 'https://www.tiktok.com/@ana'

    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client._loaded(Mock())
        evaluate.call_args.args[2](True, None)

    callback.assert_not_called()
    assert client.after_load is callback
    assert client.ready is False


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_command_recovers_when_cached_ready_flag_is_false(platform):
    client = make_client(platform)
    callback = Mock()
    with patch('ui.webview_client.wx.CallLater'), patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client.execute('toggle', None, callback)
        script = evaluate.call_args.args[1]
        assert '__accessibleIsReady' in script
        assert '__accessibleRun' in script
        evaluate.call_args.args[2]({'ok': True, 'paused': True}, None)
    callback.assert_called_once_with({'ok': True, 'paused': True})


def test_old_retry_cannot_replace_a_new_navigation():
    client = make_client()
    client.navigate('https://www.tiktok.com/@ana')
    event = Mock()
    event.GetTarget.return_value = ''
    with patch('ui.webview_client.wx.CallLater') as later:
        client._error(event)
    retry = later.call_args.args[1]
    client.navigate('https://www.tiktok.com/@ana/video/123')
    client.view.LoadURL.reset_mock()
    retry()
    client.view.LoadURL.assert_not_called()


def test_load_error_preserves_recovery_started_by_command_callback():
    client = make_client()
    returned = Mock()
    def cancelled(result):
        client.navigate('https://www.tiktok.com/@ana/video/123', returned)
    client.pending = {'callback': cancelled, 'timer': Mock()}
    event = Mock()
    event.GetTarget.return_value = ''
    client._error(event)
    assert client.after_load is returned
    assert client._retry_url == 'https://www.tiktok.com/@ana/video/123'
    client.on_error.assert_not_called()


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_inactive_network_does_not_execute_commands(platform):
    client = make_client(platform)
    client.active = False
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client.execute('toggle', None, Mock())
        evaluate.assert_not_called()


def test_comment_replies_are_not_accepted_yet():
    client = make_client()
    with pytest.raises(ValueError, match='Comando desconhecido'):
        client.execute('reply_comment', None, Mock())



def navigating_event(url):
    event = Mock()
    event.IsTargetMainFrame.return_value = True
    event.GetURL.return_value = url
    return event


VIDEO = 'https://www.tiktok.com/@ana/video/7693578824465927444'


def test_same_page_renavigation_reruns_play_silently():
    client = make_client()
    client.target_url = VIDEO
    client.view.GetCurrentURL.return_value = VIDEO
    callback, post_load = Mock(), Mock()
    client._last_after_load = post_load
    client.pending = {'callback': callback, 'timer': Mock(), 'action': 'play'}
    with patch('ui.webview_client.wx.CallAfter') as deferred:
        client._navigating(navigating_event(VIDEO))
    deferred.call_args.args[0]()
    assert callback.call_args.args[0] == {'ok': False, 'ignored': True}
    assert client.after_load is post_load
    assert client._rearms == 1


def test_same_page_renavigation_during_refresh_is_silent():
    client = make_client()
    client.target_url = VIDEO
    client.view.GetCurrentURL.return_value = VIDEO
    callback = Mock()
    client.pending = {'callback': callback, 'timer': Mock(), 'action': 'refresh_info'}
    with patch('ui.webview_client.wx.CallAfter') as deferred:
        client._navigating(navigating_event(VIDEO))
    deferred.call_args.args[0]()
    assert callback.call_args.args[0] == {'ok': False, 'ignored': True}


def test_rerun_stops_after_two_attempts_and_then_reports_the_change():
    client = make_client()
    client.target_url = VIDEO
    client.view.GetCurrentURL.return_value = VIDEO
    client._last_after_load = Mock()
    client._rearms = 2
    callback = Mock()
    client.pending = {'callback': callback, 'timer': Mock(), 'action': 'play'}
    with patch('ui.webview_client.wx.CallAfter') as deferred:
        client._navigating(navigating_event(VIDEO))
    deferred.call_args.args[0]()
    assert callback.call_args.args[0]['ok'] is False and 'ignored' not in callback.call_args.args[0]


def test_navigation_to_another_page_still_cancels_play_with_a_message():
    client = make_client()
    client.target_url = VIDEO
    client.view.GetCurrentURL.return_value = VIDEO
    client._last_after_load = Mock()
    callback = Mock()
    client.pending = {'callback': callback, 'timer': Mock(), 'action': 'play'}
    with patch('ui.webview_client.wx.CallAfter') as deferred:
        client._navigating(navigating_event('https://www.tiktok.com/@other/video/999'))
    deferred.call_args.args[0]()
    assert 'A página mudou' in callback.call_args.args[0]['error']


def aborted_event():
    event = Mock()
    event.GetTarget.return_value = ''
    event.GetURL.return_value = 'https://www.tiktok.com/'
    event.GetInt.return_value = 0
    event.GetString.return_value = 'COREWEBVIEW2_WEB_ERROR_STATUS_CONNECTION_ABORTED'
    return event


def test_aborted_navigation_is_not_announced_while_another_page_loads():
    client = make_client()
    client.ready = False
    client.generation = 3
    with patch('ui.webview_client.wx.CallLater') as later:
        client._error(aborted_event())
    client.on_error.assert_not_called()
    assert later.call_args.args[0] == 4000


def test_aborted_navigation_is_a_failure_only_if_nothing_loads_afterwards():
    client = make_client()
    client.ready = False
    client.generation = 3
    client._retry_url = None
    pending_callback = Mock()
    client.pending = {'callback': pending_callback, 'timer': Mock(), 'action': 'play'}
    client._aborted_without_load(3, '')
    pending_callback.assert_called_once()
    assert 'Falha ao carregar a página' in pending_callback.call_args.args[0]['error']


def test_aborted_watch_is_ignored_once_the_page_loaded_or_changed():
    client = make_client()
    client.generation = 5
    client.ready = True
    client._aborted_without_load(5, '')
    client.ready = False
    client._aborted_without_load(4, '')
    client.on_error.assert_not_called()


def test_a_loaded_page_cancels_the_abort_watch():
    client = make_client()
    watch = Mock()
    client._abort_watch = watch
    client._stop_abort_watch()
    watch.Stop.assert_called_once()
    assert client._abort_watch is None




def test_internal_platform_navigation_is_not_vetoed():
    view = Mock()
    client = WebViewClient(view, "TikTok", Mock(), Mock())
    client.ready = True

    event = Mock()
    event.IsTargetMainFrame.return_value = True
    event.GetURL.return_value = "https://www.tiktok.com/@ana/video/456"

    with patch("link_router.open_in_default_browser") as mock_open:
        client._navigating(event)
        event.Veto.assert_not_called()
        mock_open.assert_not_called()


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_external_link_navigation_is_vetoed_and_opened_in_default_browser(platform):
    client = make_client(platform)
    client.ready = True
    event = Mock()
    event.IsTargetMainFrame.return_value = True
    event.GetURL.return_value = 'https://open.spotify.com/track/123'
    with patch('link_router.open_in_default_browser') as open_browser:
        client._navigating(event)
        event.Veto.assert_called_once()
        open_browser.assert_called_once_with('https://open.spotify.com/track/123')
        assert client.ready is True
        assert client.generation == 0


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube'])
def test_auth_domain_navigation_is_allowed_in_webview(platform):
    client = make_client(platform)
    client.ready = True
    event = Mock()
    event.IsTargetMainFrame.return_value = True
    event.GetURL.return_value = 'https://accounts.google.com/o/oauth2/auth'
    with patch('link_router.open_in_default_browser') as open_browser:
        client._navigating(event)
        event.Veto.assert_not_called()
        event.Skip.assert_called_once()
        open_browser.assert_not_called()


def test_live_chat_commands_are_allowed_actions():
    assert 'toggle_live_chat' in ACTIONS
    assert 'read_live_chat' in ACTIONS


def test_live_subdomain_navigation_is_not_vetoed():
    view = Mock()
    client = WebViewClient(view, "TikTok", Mock(), Mock())
    client.ready = True

    event = Mock()
    event.IsTargetMainFrame.return_value = True
    event.GetURL.return_value = "https://live.tiktok.com/@ana"

    with patch("link_router.open_in_default_browser") as mock_open:
        client._navigating(event)
        event.Veto.assert_not_called()
        mock_open.assert_not_called()


def test_spontaneous_live_chat_message_is_dispatched_to_handler():
    client = make_client("TikTok")
    client.ready = True
    received = []
    client.on_live_chat = lambda text: received.append(text)

    event = Mock()
    event.GetURL.return_value = "https://www.tiktok.com/@ana/live"
    event.GetString.return_value = json.dumps({"type": "live_chat", "text": "Bruno: Olá a todos!"})

    client._message(event)
    assert received == ["Bruno: Olá a todos!"]


def test_instagram_unavailable_page_after_site_redirect_returns_to_reels():
    client = make_client('Instagram')
    client.on_notice = Mock()
    client.view.GetCurrentURL.return_value = 'https://www.instagram.com/accounts/onetap/'
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client._loaded(Mock())
        unavailable_check = evaluate.call_args_list[0]
        assert unavailable_check.args[1] == INSTAGRAM_UNAVAILABLE_SCRIPT
        unavailable_check.args[2](True, None)

    client.view.LoadURL.assert_called_once_with('https://www.instagram.com/reels/')
    client.on_notice.assert_called_once()


def test_instagram_unavailable_recovery_happens_only_once():
    client = make_client('Instagram')
    client.view.GetCurrentURL.return_value = 'https://www.instagram.com/accounts/onetap/'
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client._loaded(Mock())
        evaluate.call_args_list[0].args[2](True, None)
        evaluate.reset_mock()
        client._loaded(Mock())
        scripts = [call.args[1] for call in evaluate.call_args_list]

    assert not any(script == INSTAGRAM_UNAVAILABLE_SCRIPT for script in scripts)
    client.view.LoadURL.assert_called_once()


def test_instagram_unavailable_page_requested_by_the_user_is_kept():
    client = make_client('Instagram')
    client.navigate('https://www.instagram.com/reel/AAAAAAAAAAA/')
    client.view.LoadURL.reset_mock()
    client.view.GetCurrentURL.return_value = 'https://www.instagram.com/reel/AAAAAAAAAAA/'
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client._loaded(Mock())
        scripts = [call.args[1] for call in evaluate.call_args_list]

    assert not any(script == INSTAGRAM_UNAVAILABLE_SCRIPT for script in scripts)
    client.view.LoadURL.assert_not_called()


@pytest.mark.parametrize('platform', ['TikTok', 'YouTube'])
def test_unavailable_page_check_is_instagram_only(platform):
    client = make_client(platform)
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client._loaded(Mock())
        scripts = [call.args[1] for call in evaluate.call_args_list]
    assert not any(script == INSTAGRAM_UNAVAILABLE_SCRIPT for script in scripts)


def test_instagram_available_page_is_not_left():
    client = make_client('Instagram')
    client.view.GetCurrentURL.return_value = 'https://www.instagram.com/reels/DgXkekuRc64/'
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client._loaded(Mock())
        evaluate.call_args_list[0].args[2](False, None)
    client.view.LoadURL.assert_not_called()


def test_position_is_read_without_occupying_the_command_queue():
    client = make_client()
    client.alive = client.ready = client.active = True
    answers = []
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        assert client.read_position(answers.append) is True
    assert client.pending is None
    assert 'window.__accessiblePosition' in evaluate.call_args.args[1]
    evaluate.call_args.args[2]({'position': 3, 'duration': 9}, None)
    evaluate.call_args.args[2](None, 'falhou')
    evaluate.call_args.args[2]('texto', None)
    assert answers == [{'position': 3, 'duration': 9}, None, None]


def test_position_is_not_read_from_a_page_that_is_not_the_active_platform():
    client = make_client()
    client.alive = client.ready = True
    client.active = False
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        assert client.read_position(Mock()) is False
    evaluate.assert_not_called()


def test_a_position_answer_from_a_replaced_document_is_dropped():
    client = make_client()
    client.alive = client.ready = client.active = True
    callback = Mock()
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client.read_position(callback)
    client.generation += 1
    evaluate.call_args.args[2]({'position': 3}, None)
    callback.assert_not_called()


def test_pausing_from_the_menu_keeps_the_platform_active():
    client = make_client()
    client.alive = client.ready = client.active = True
    client.pause_media()
    assert client.active is True
    assert '__accessibleSetQuiet?.(true)' in client.view.RunScriptAsync.call_args.args[0]


def test_a_page_paused_while_loading_stays_silent_once_loaded():
    # Tabs passed through quickly leave a page loading; Voltar comes before it is ready.
    client = make_client()
    client.alive = client.active = True
    client.ready = False
    client.pause_media()
    client.view.RunScriptAsync.reset_mock()
    with patch('ui.webview_client.webview_native.evaluate') as evaluate:
        client._loaded(Mock())
        evaluate.call_args.args[2](True, None)
    assert any('__accessibleSetQuiet?.(true)' in call.args[0]
               for call in client.view.RunScriptAsync.call_args_list)


def test_asking_for_the_video_again_ends_the_silence_of_the_menu():
    client = make_client()
    client.alive = client.ready = client.active = True
    client.pause_media()
    with patch('ui.webview_client.wx.CallLater'), patch('ui.webview_client.webview_native.evaluate'):
        client.execute('play', None, Mock())
    assert client.quiet is False


@pytest.mark.parametrize('url, live', [
    ('https://www.tiktok.com/@ana/live', True), ('https://www.tiktok.com/@ana/live/?x=1', True),
    ('https://live.tiktok.com/@ana', True), ('https://www.tiktok.com/live', True),
    ('https://www.tiktok.com/@ana/video/1', False), ('https://www.tiktok.com/foryou', False),
    ('https://www.tiktok.com/@live', False), ('https://www.tiktok.com/@ana/livestream', False),
    ('https://example.com/@ana/live', False), ('', False), (None, False),
])
def test_a_live_is_recognized_by_the_page_address(url, live):
    assert is_tiktok_live_url(url) is live


@pytest.mark.parametrize('active, reloaded', [(True, True), (False, False)])
def test_a_refused_video_is_retried_only_while_its_page_is_still_wanted(active, reloaded):
    client = make_client('TikTok')
    client.on_notice = Mock()
    client.navigate('https://www.tiktok.com/@ana/video/123')
    client.view.LoadURL.reset_mock()
    event = Mock()
    event.GetTarget.return_value = ''
    with patch('ui.webview_client.wx.CallLater') as later:
        client._error(event)
    client.active = active  # Esc back to the list makes the page inactive
    later.call_args.args[1]()
    assert client.view.LoadURL.called is reloaded
