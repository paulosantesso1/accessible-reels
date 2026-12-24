from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import wx

from tiktok.video_controls import VideoControlError
from ui.app_frame import MainFrame
from ui.video_link import parse_video_link
from ui.webview_client import WebViewClient


@pytest.mark.parametrize('value, platform, url', [
    (' https://www.tiktok.com/@ana/video/123?share=1 ', 'TikTok', 'https://www.tiktok.com/@ana/video/123'),
    ('https://www.tiktok.com/@ana/live', 'TikTok', 'https://www.tiktok.com/@ana/live'),
    ('https://live.tiktok.com/@ana', 'TikTok', 'https://www.tiktok.com/@ana/live'),
    ('https://live.tiktok.com/@ana/live', 'TikTok', 'https://www.tiktok.com/@ana/live'),
    ('instagram.com/reels/ABC_123/?igsh=x', 'Instagram', 'https://www.instagram.com/reel/ABC_123/'),
    ('https://vm.tiktok.com/ABC123/', 'TikTok', 'https://vm.tiktok.com/ABC123/'),
    ('https://vt.tiktok.com/ABC123/?x=1', 'TikTok', 'https://vt.tiktok.com/ABC123/'),
    ('https://www.tiktok.com/t/ABC123/', 'TikTok', 'https://www.tiktok.com/t/ABC123/'),
    ('https://www.youtube.com/shorts/AbCdEfGhI_j', 'YouTube', 'https://www.youtube.com/shorts/AbCdEfGhI_j'),
    ('https://www.kwai.com/@ana.k/video/5212345678901234567?page_source=x', 'Kwai',
     'https://www.kwai.com/@ana.k/video/5212345678901234567'),
    ('m.kwai.com/@ana/video/123/', 'Kwai', 'https://www.kwai.com/@ana/video/123'),
])
def test_recognizes_video_links(value, platform, url):
    assert parse_video_link(value) == (platform, url)


@pytest.mark.parametrize('value', ['', 'javascript:alert(1)', 'https://example.com/reel/ABC/',
    'https://instagram.com.evil.test/reel/ABC/', 'https://user@instagram.com/reel/ABC/',
    'https://instagram.com:444/reel/ABC/', 'https://instagram.com/ana/',
    'https://instagram.com/p/ABC_123/', 'https://www.instagram.com/p/ABC_123/?igsh=x',
    'https://vm.tiktok.com/', 'https://instagram.com\\@evil.test/reel/ABC/',
    'https://www.youtube.com/watch?v=AbCdEfGhI_j', 'https://youtu.be/AbCdEfGhI_j',
    'https://music.youtube.com/watch?v=AbCdEfGhI_j',
    'https://www.tiktok.com/@ana/livestream', 'https://www.tiktok.com/@ana/live/extra',
    'https://www.kwai.com/', 'https://www.kwai.com/search?query=gato', 'https://www.kwai.com/@ana',
    'https://kwai.com.evil.test/@ana/video/123', 'https://www.kwai.com/@ana/video/abc'])
def test_rejects_invalid_links(value):
    with pytest.raises(VideoControlError):
        parse_video_link(value)


def test_open_link_selects_network_and_plays_after_load():
    frame = Mock()
    frame.clients = {}
    frame._active_name = 'Instagram'
    frame._closing_app = False
    MainFrame.open_video_link(frame, 'https://instagram.com/reel/ABC/')
    frame.network.SetStringSelection.assert_called_once_with('Instagram')
    kwargs = frame.open_network.call_args.kwargs
    assert kwargs['url'] == 'https://www.instagram.com/reel/ABC/'
    frame.dispatch.assert_not_called()
    kwargs['after_load']()
    frame.dispatch.assert_called_once_with('play')


def test_open_link_preserves_pending_action():
    frame = Mock()
    frame.clients = {'TikTok': Mock(pending={'token': 'pending'})}
    MainFrame.open_video_link(frame, 'https://instagram.com/reel/ABC/')
    frame.open_network.assert_not_called()
    frame.network.SetStringSelection.assert_not_called()


def test_short_link_navigates_existing_view_without_replacing_session():
    view = Mock()
    client = WebViewClient(view, 'TikTok', Mock(), Mock())
    callback = Mock()
    client.navigate('https://vm.tiktok.com/ABC123/', callback)
    view.LoadURL.assert_called_once_with('https://vm.tiktok.com/ABC123/')
    assert client.after_load is callback
    assert client.view is view


def test_delayed_play_is_skipped_after_switching_network():
    frame = Mock()
    frame.clients = {}
    frame._active_name = 'TikTok'
    frame._closing_app = False
    MainFrame.open_video_link(frame, 'https://instagram.com/reel/ABC/')
    frame.open_network.call_args.kwargs['after_load']()
    frame.dispatch.assert_not_called()


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube', 'Kwai'])
def test_first_loaded_video_refreshes_its_details_automatically(platform):
    current = Mock()
    frame = SimpleNamespace(_active_name=platform, _closing_app=False,
                            clients={platform: Mock(after_load=None)},
                            _pending_page_focus=None, current=Mock(return_value=current),
                            status=Mock(), dispatch=Mock())
    MainFrame.loaded(frame, platform)
    frame.dispatch.assert_called_once_with('refresh_info')
    assert 'carregado' in frame.status.call_args.args[0]


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube', 'Kwai'])
def test_automatic_detail_refresh_does_not_announce_author_or_description(platform):
    frame = SimpleNamespace(platform_data={platform: {}}, _active_name=platform,
                            comment_input=Mock(), _restore_fields=Mock(), status=Mock(),
                            _read_player_states=Mock(), _live_chat_hint=Mock(return_value=''))
    MainFrame._result(frame, platform, 'refresh_info', None,
                      {'ok': True, 'author': '@ana', 'description': 'Descrição automática.'})
    frame.status.assert_not_called()


@pytest.mark.parametrize('platform', ['TikTok', 'Instagram', 'YouTube', 'Kwai'])
@pytest.mark.parametrize('action', ['next_video', 'previous_video'])
def test_video_navigation_does_not_announce_automatic_details(platform, action):
    frame = SimpleNamespace(platform_data={platform: {}}, _active_name=platform,
                            comment_input=Mock(), _restore_fields=Mock(), status=Mock(),
                            _read_player_states=Mock(), _live_chat_hint=Mock(return_value=''))
    MainFrame._result(frame, platform, action, None,
                      {'ok': True, 'author': '@ana', 'description': 'Descrição automática.'})
    frame.status.assert_not_called()


@pytest.fixture
def link_dialog():
    """The real Ctrl+O dialog, never shown: its own GetValue() lags behind the field."""
    app = wx.App(False)
    dialog = wx.TextEntryDialog(None, 'Cole a URL', 'Abrir link a partir de uma URL')
    yield dialog
    dialog.Destroy()
    app.Destroy()


def confirm_typed_link(dialog, value):
    field = next(child for child in dialog.GetChildren() if isinstance(child, wx.TextCtrl))
    field.SetValue(value)
    event = Mock()
    event.GetEventObject.return_value = dialog.FindWindow(wx.ID_OK)
    frame = Mock()
    MainFrame._confirm_video_link(frame, event)
    return frame, event


def test_an_invalid_link_is_announced_and_keeps_the_dialog_open(link_dialog):
    frame, event = confirm_typed_link(link_dialog, 'não é um link')
    frame.status.assert_called_once()
    assert frame.status.call_args.args[0].startswith('Link inválido.')
    event.Skip.assert_not_called()


@pytest.mark.parametrize('value', [
    'https://www.tiktok.com/@oflavioandradde/video/7721119926450228500',
    'https://instagram.com/reel/ABC/',
])
def test_a_link_typed_in_the_field_closes_the_dialog_without_a_message(link_dialog, value):
    # The field is read as it is when Abrir vídeo is pressed, not as it was when the dialog opened.
    frame, event = confirm_typed_link(link_dialog, value)
    frame.status.assert_not_called()
    event.Skip.assert_called_once()
