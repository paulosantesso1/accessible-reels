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
WM_INITMENUPOPUP = 0x0117
WM_KEYDOWN, MN_GETHMENU, MF_BYPOSITION, MF_HILITE = 0x0100, 0x01E1, 0x0400, 0x0080
VK_TAB, VK_RETURN, VK_ESCAPE, VK_LEFT, VK_RIGHT, VK_DOWN = 0x09, 0x0D, 0x1B, 0x25, 0x27, 0x28
user32 = ctypes.windll.user32
user32.SendMessageW.restype = ctypes.c_void_p
user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p)
user32.GetMenu.restype = user32.GetSubMenu.restype = ctypes.c_void_p
user32.GetSubMenu.argtypes = (ctypes.c_void_p, ctypes.c_int)
user32.FindWindowW.restype = wintypes.HWND
user32.GetMenuItemCount.argtypes = (ctypes.c_void_p,)
user32.GetMenuState.argtypes = (ctypes.c_void_p, wintypes.UINT, wintypes.UINT)
user32.GetMenuStringW.argtypes = (ctypes.c_void_p, wintypes.UINT, wintypes.LPWSTR, ctypes.c_int, wintypes.UINT)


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

        highlighted = []

        def bar_labels(menu):
            return [item.GetItemLabelText() for item in menu.GetMenuItems()]

        def bar_handle():
            return user32.GetSubMenu(user32.GetMenu(wintypes.HWND(frame.GetHandle())), 2)

        def press_in_menu(*codes):
            """Queue keys for the popup's own loop, noting the item each one finds."""
            def step(remaining):
                note_highlight()
                user32.PostMessageW(wintypes.HWND(frame.GetHandle()), WM_KEYDOWN, remaining[0], 0)
                if len(remaining) > 1:
                    wx.CallLater(150, check(lambda: step(remaining[1:])))
            wx.CallLater(250, check(lambda: step(codes)))

        def note_highlight():
            menu = user32.SendMessageW(wintypes.HWND(user32.FindWindowW('#32768', None)), MN_GETHMENU, 0, 0)
            for index in range(user32.GetMenuItemCount(menu)):
                if user32.GetMenuState(menu, index, MF_BYPOSITION) & MF_HILITE:
                    text = ctypes.create_unicode_buffer(200)
                    user32.GetMenuStringW(menu, index, text, 200, MF_BYPOSITION)
                    highlighted.append(text.value.split('\t')[0])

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
            assert wx.Window.FindFocus() is frame.hide_interface_button
            key(wx.WXK_UP)
            assert wx.Window.FindFocus() is frame.search_button
            key(wx.WXK_UP)
            assert wx.Window.FindFocus() is frame.back_button
            key(wx.WXK_UP)
            assert wx.Window.FindFocus() is frame.player_tabs
            walked = []
            for _ in range(len(frame._player_order) - 1):
                key(wx.WXK_DOWN)
                walked.append(wx.Window.FindFocus())
            assert walked == frame._player_order[1:], 'ordem das setas'
            key(wx.WXK_DOWN)
            assert wx.Window.FindFocus() is frame.actions_button
            for control in frame._player_order:
                assert control.IsShownOnScreen() and control.AcceptsFocus()
            for control in (frame.back_button, frame.play_button, frame.actions_button):
                assert exposed(control, ACC_ROLE) == ROLE_BUTTON
                assert exposed(control, ACC_NAME) == control.GetLabel()
            # The button hides everything, and its shortcut brings the focus back to it.
            frame.hide_interface_button.SetFocus()
            key(wx.WXK_RETURN)
            assert frame.activities.GetSelection() == frame.hidden_page
            assert status.call_args.args[0] == 'Interface oculta. Alt+O mostra de novo.'
            frame.ProcessEvent(wx.CommandEvent(wx.wxEVT_MENU, int(frame._accelerator_ids['toggle_interface'])))
            assert frame.activities.GetSelection() == 0
            assert status.call_args.args[0] == 'Interface visível.'
            assert wx.Window.FindFocus() is frame.hide_interface_button
            frame.actions_button.SetFocus()
            # Esc closes the real menu, runs nothing and leaves the focus on the button.
            press_in_menu(VK_ESCAPE)
            key(wx.WXK_RETURN)
            assert highlighted == ['Curtir ou descurtir']
            frame.clients['TikTok'].execute.assert_not_called()
            assert wx.Window.FindFocus() is frame.actions_button
            # Enter runs the first item, with the same announcement as Alt+L.
            press_in_menu(VK_RETURN)
            key(wx.WXK_RETURN)
            assert frame.clients['TikTok'].execute.call_args.args[0] == 'toggle_like'
            assert frame.player_focus_target is frame.actions_button
            answer({'ok': True, 'state': True})
            assert status.call_args.args[0] == 'Curtida adicionada.'
            assert wx.Window.FindFocus() is frame.actions_button
            # The arrows walk the items, and the like is now named by its state.
            highlighted.clear()
            press_in_menu(VK_DOWN, VK_DOWN, VK_ESCAPE)
            key(wx.WXK_RETURN)
            assert highlighted == ['Descurtir', 'Comentários', 'Baixar vídeo']
            # Only Up and Down move: sideways arrows and Tab stay on the item.
            highlighted.clear()
            press_in_menu(VK_RIGHT, VK_LEFT, VK_TAB, VK_ESCAPE)
            key(wx.WXK_RETURN)
            assert highlighted == ['Descurtir'] * 4, highlighted
            # In a live the menu opens on the chat, and the menu bar has it too.
            frame.clients['TikTok'].view.GetCurrentURL.return_value = 'https://www.tiktok.com/@ana/live'
            highlighted.clear()
            press_in_menu(VK_ESCAPE)
            key(wx.WXK_RETURN)
            assert highlighted == ['Ativar ou desativar leitura do chat da live']
            bar = [menu for menu, title in frame.GetMenuBar().GetMenus() if title == '&Ações'][0]
            assert bar_labels(bar)[0] != highlighted[0]
            user32.SendMessageW(frame.GetHandle(), WM_INITMENUPOPUP, bar_handle(), 0)
            assert bar_labels(bar)[0] == highlighted[0]
            frame.clients['TikTok'].view.GetCurrentURL.return_value = 'https://www.tiktok.com/foryou'
            user32.SendMessageW(frame.GetHandle(), WM_INITMENUPOPUP, bar_handle(), 0)
            assert not any('chat' in label or 'Pesquisar' in label for label in bar_labels(bar))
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
            frame._invoke_shortcut('select_kwai')
            wx.CallLater(400, check(on_kwai))

        def on_kwai():
            assert frame._active_name == 'Kwai'
            # Kwai's site cannot like or save: the menu starts at the comments.
            frame.actions_button.SetFocus()
            highlighted.clear()
            press_in_menu(VK_ESCAPE)
            key(wx.WXK_RETURN)
            assert highlighted == ['Comentários'], highlighted
            key(wx.WXK_UP)
            assert wx.Window.FindFocus() is frame.progress_slider
            frame.Close()

        frame.Show()
        wx.CallLater(500, check(open_tiktok))
        wx.CallLater(15000, frame.Close)
        app.MainLoop()
    if errors:
        raise SystemExit('Falhou: ' + '; '.join(errors))
    print('Player: ordem, setas, nomes e valores expostos, menu Ações, progresso, volume, Voltar e Kwai confirmados.')


if __name__ == '__main__':
    main()
