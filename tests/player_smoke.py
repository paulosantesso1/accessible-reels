"""Exercise the Player on the real window without accessing any network.

Run: python -m tests.player_smoke (Windows desktop required).
The page bridge is simulated; the window, controls, keyboard events, focus and
what Windows exposes to a screen reader (MSAA name, role and value) are real.
"""
import ctypes
import ctypes.wintypes as wintypes
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

import pythoncom
import wx

from ui.app_frame import MainFrame

ROLE_LINK, ROLE_BUTTON, ROLE_SLIDER = 30, 43, 51
ACC_NAME, ACC_VALUE, ACC_ROLE = -5003, -5004, -5006


def exposed(window, prop, child=0):
    """What a screen reader gets from Windows for this control."""
    pointer = ctypes.c_void_p()
    iid = (ctypes.c_byte * 16).from_buffer_copy(bytes(pythoncom.IID_IDispatch))
    ctypes.oledll.oleacc.AccessibleObjectFromWindow(
        wintypes.HWND(window.GetHandle()), ctypes.c_ulong(-4 & 0xFFFFFFFF), iid, ctypes.byref(pointer))
    dispatch = pythoncom.ObjectFromAddress(pointer.value, pythoncom.IID_IDispatch)
    return dispatch.Invoke(prop, 0, pythoncom.DISPATCH_PROPERTYGET, 1, child)


def main():
    app = wx.App(False)
    errors = []
    with patch('ui.app_frame.webview_profile_path', return_value=Path(tempfile.mkdtemp())), \
         patch('ui.app_frame.can_self_update', return_value=False), \
         patch('ui.app_frame.has_seen_current_release', return_value=True), \
         patch('ui.app_frame.take_whats_new', return_value=None), \
         patch('video_download.check_for_ytdlp_updates'), \
         patch('ui.app_frame.WebViewClient', side_effect=lambda *args, **kwargs: Mock(pending=None, active=True)), \
         patch.object(MainFrame, 'status') as status:
        frame = MainFrame()

        def check(fn):
            def run():
                try:
                    fn()
                except Exception as error:
                    import traceback
                    errors.append(traceback.format_exc() or repr(error))
                    frame.Close()
            return run

        def key(code, target=None):
            event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
            event.SetKeyCode(code)
            event.SetEventObject(target or wx.Window.FindFocus())
            frame.GetEventHandler().ProcessEvent(event)

        def answer(result):
            client = frame.clients[frame._active_name]
            callback = client.execute.call_args.args[2]
            client.execute.reset_mock()
            callback(result)

        def open_tiktok():
            frame._invoke_shortcut('select_tiktok')
            wx.CallLater(400, check(player_opened))

        def player_opened():
            assert frame.activities.GetSelection() == 0
            assert wx.Window.FindFocus() is frame.description_link
            assert frame.description_link.GetLabel() == 'Carregando vídeo...'
            assert exposed(frame.description_link, ACC_ROLE, 1) == ROLE_LINK
            frame._result('TikTok', 'refresh_info', None, {
                'ok': True, 'author': '@ana', 'description': 'Gato tocando piano & violão',
                'link': 'https://www.tiktok.com/@ana/video/1'})
            assert frame.description_link.GetLabel() == 'Gato tocando piano & violão'
            # The name a screen reader gets, not only what wx stores.
            assert exposed(frame.description_link, ACC_NAME, 1) == 'Gato tocando piano & violão'
            assert frame.author_link.GetLabel() == '@ana'
            # Arrow keys walk every control, top to bottom, sliders included.
            key(wx.WXK_UP)
            assert wx.Window.FindFocus() is frame.search_button
            walked = []
            for _ in range(12):
                key(wx.WXK_DOWN)
                walked.append(wx.Window.FindFocus())
            assert walked == frame._player_order[1:], 'ordem das setas'
            key(wx.WXK_DOWN)
            assert wx.Window.FindFocus() is frame.comments_button
            for control in frame._player_order:
                assert control.IsShownOnScreen() and control.AcceptsFocus()
            for control in (frame.back_button, frame.play_button, frame.like_button, frame.comments_button):
                assert exposed(control, ACC_ROLE) == ROLE_BUTTON
                assert exposed(control, ACC_NAME) == control.GetLabel()
            # Like through the button: same announcement as Alt+L, name only after the page answers.
            frame.like_button.SetFocus()
            key(wx.WXK_RETURN)
            assert frame.clients['TikTok'].execute.call_args.args[0] == 'toggle_like'
            assert frame.player_focus_target is frame.like_button
            assert frame.like_button.GetLabel().startswith('Curtir ou descurtir ')
            answer({'ok': True, 'state': True})
            assert status.call_args.args[0] == 'Curtida adicionada.'
            assert exposed(frame.like_button, ACC_NAME).startswith('Descurtir ')
            assert wx.Window.FindFocus() is frame.like_button
            frame.progress_slider.SetFocus()
            wx.CallLater(300, check(progress_focused))

        def progress_focused():
            # Taking the focus reads the position, silently.
            client = frame.clients['TikTok']
            client.execute.assert_not_called()
            assert exposed(frame.progress_slider, ACC_VALUE) in (None, '')
            spoken = status.call_count
            client.read_position.call_args.args[0]({'position': 12, 'duration': 45, 'paused': False, 'volume': 0.4})
            assert status.call_count == spoken
            assert exposed(frame.progress_slider, ACC_ROLE) == ROLE_SLIDER
            assert exposed(frame.progress_slider, ACC_NAME).startswith('Progresso ')
            assert exposed(frame.progress_slider, ACC_VALUE) == '12 segundos de 45 segundos'
            assert exposed(frame.volume_slider, ACC_NAME).startswith('Volume ')
            assert exposed(frame.volume_slider, ACC_VALUE) == '40%'
            assert exposed(frame.play_button, ACC_NAME).startswith('Pausar ')
            # Right arrow seeks 15 seconds, announced like Alt+Shift+Right.
            key(wx.WXK_RIGHT)
            assert client.execute.call_args.args[:2] == ('seek', 15)
            answer({'ok': True, 'position': 27})
            assert status.call_args.args[0] == 'Posição: 0 minutos e 27 segundos.'
            assert exposed(frame.progress_slider, ACC_VALUE) == '27 segundos de 45 segundos'
            # Up and Down leave the slider instead of changing it.
            key(wx.WXK_UP)
            assert wx.Window.FindFocus() is frame.volume_slider
            wx.CallLater(300, check(volume_focused))

        def volume_focused():
            client = frame.clients['TikTok']
            client.read_position.call_args.args[0]({'position': 27, 'duration': 45, 'paused': False, 'volume': 0.4})
            key(wx.WXK_LEFT)
            assert client.execute.call_args.args[0] == 'volume_down'
            answer({'ok': True, 'volume': 0.35})
            assert status.call_args.args[0] == 'Volume: 35%.'
            assert exposed(frame.volume_slider, ACC_VALUE) == '35%'
            # Voltar pauses and shows the start menu, without reloading the page.
            frame.back_button.SetFocus()
            spoken = status.call_count
            key(wx.WXK_RETURN)
            client.pause_media.assert_called_once_with()
            client.navigate.assert_not_called()
            assert status.call_count == spoken
            wx.CallLater(300, check(on_menu))

        def on_menu():
            assert frame.activities.GetSelection() == frame.start_menu_page
            assert wx.Window.FindFocus() is frame.start_menu
            assert frame.start_menu.GetString(0) == 'TikTok, aberto'
            frame.start_menu.SetSelection(0)
            key(wx.WXK_RETURN)
            wx.CallLater(300, check(back_on_player))

        def back_on_player():
            client = frame.clients['TikTok']
            assert frame.activities.GetSelection() == 0
            assert wx.Window.FindFocus() is frame.description_link
            client.navigate.assert_not_called()
            assert client.execute.call_args.args[0] == 'play'
            answer({'ok': True, 'paused': False})
            assert status.call_args.args[0] == 'Reproduzindo vídeo.'
            # Kwai's site cannot like or save: those buttons are not there.
            frame._invoke_shortcut('select_kwai')
            wx.CallLater(400, check(on_kwai))

        def on_kwai():
            assert frame._active_name == 'Kwai'
            assert not frame.like_button.IsShown() and not frame.favorite_button.IsShown()
            frame.download_button.SetFocus()
            key(wx.WXK_UP)
            assert wx.Window.FindFocus() is frame.progress_slider
            frame.Close()

        frame.Show()
        wx.CallLater(500, check(open_tiktok))
        wx.CallLater(15000, frame.Close)
        app.MainLoop()
    if errors:
        raise SystemExit('Falhou: ' + '; '.join(errors))
    print('Player: ordem, setas, nomes e valores expostos, curtir, progresso, volume, Voltar e Kwai confirmados.')


if __name__ == '__main__':
    main()
