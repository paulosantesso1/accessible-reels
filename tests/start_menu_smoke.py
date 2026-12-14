"""Exercise the start menu on the real window without accessing any network.

Run: python -m tests.start_menu_smoke (Windows desktop required).
The page bridge is simulated; the window, list, keyboard events and focus are real wx.
"""
import ctypes
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

import wx

from ui.app_frame import MainFrame
from ui.start_menu import start_menu_labels


def main():
    app = wx.App(False)
    errors = []
    with patch('ui.app_frame.webview_profile_path', return_value=Path(tempfile.mkdtemp())), \
         patch('ui.app_frame.can_self_update', return_value=False), \
         patch('ui.app_frame.has_seen_current_release', return_value=True), \
         patch('ui.app_frame.take_whats_new', return_value=('9.9.9', 'Nota de teste.')), \
         patch('video_download.check_for_ytdlp_updates'), \
         patch('ui.app_frame.WebViewClient', side_effect=lambda *args, **kwargs: Mock(pending=None)), \
         patch.object(MainFrame, 'status') as status:
        frame = MainFrame()

        def check(fn):
            def run():
                try:
                    fn()
                except Exception as error:
                    errors.append(repr(error))
                    frame.Close()
            return run

        def close_whats_new():
            # The startup dialog is a native message box: close it as the user
            # would, so the focus restore being checked is the real one.
            dialog = ctypes.windll.user32.FindWindowW('#32770', 'Novidades')
            assert dialog, 'o diálogo de novidades não abriu'
            ctypes.windll.user32.PostMessageW(dialog, 0x0010, 0, 0)  # WM_CLOSE
            wx.CallLater(600, check(started))

        def started():
            assert frame.activities.GetSelection() == frame.start_menu_page
            assert wx.Window.FindFocus() is frame.start_menu
            assert frame.start_menu.GetStrings() == start_menu_labels(())
            assert frame.start_menu.GetSelection() == 0
            # Opening the app speaks nothing; the focused list announces itself.
            status.assert_not_called()
            assert not hasattr(frame, 'session_field')
            # Search with no platform open: Escape must bring the menu back.
            frame.start_menu.SetSelection(2)
            frame.dispatch('search')
            assert frame.activities.GetSelection() == 2
            escape = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
            escape.SetKeyCode(wx.WXK_ESCAPE)
            escape.SetEventObject(frame.query_field)
            wx.PostEvent(frame, escape)
            wx.CallLater(400, check(back_on_menu))

        def back_on_menu():
            assert frame.activities.GetSelection() == frame.start_menu_page
            assert wx.Window.FindFocus() is frame.start_menu
            assert frame.start_menu.GetSelection() == 2
            status.assert_not_called()
            frame.start_menu.SetSelection(0)
            enter = wx.KeyEvent(wx.wxEVT_KEY_DOWN)
            enter.SetKeyCode(wx.WXK_RETURN)
            enter.SetEventObject(frame.start_menu)
            wx.PostEvent(frame.start_menu, enter)
            wx.CallLater(400, check(opened_from_menu))

        def opened_from_menu():
            assert 'TikTok' in frame.views
            assert frame.activities.GetSelection() == 0
            assert wx.Window.FindFocus() is frame.player_focus_target
            assert frame.start_menu.GetString(0) == 'TikTok, aberto'
            assert frame.start_menu.GetString(1) == 'Instagram, não aberto'
            assert status.call_args.args[0].startswith('TikTok na janela do aplicativo')
            wx.PostEvent(frame, wx.CommandEvent(wx.wxEVT_MENU, frame._accelerator_ids['select_instagram']))
            wx.CallLater(400, check(opened_by_shortcut))

        def opened_by_shortcut():
            assert frame._active_name == 'Instagram'
            assert frame.activities.GetSelection() == 0
            assert frame.start_menu.GetString(1) == 'Instagram, aberto'
            # Ctrl+Enter over an item opens that item, not the platform that is
            # marked in the Plataforma menu (Instagram at this point).
            frame._show_start_menu()
            frame.start_menu.SetSelection(3)
            wx.PostEvent(frame, wx.CommandEvent(wx.wxEVT_MENU, frame._accelerator_ids['open_selected_platform']))
            wx.CallLater(400, check(opened_highlighted))

        def opened_highlighted():
            assert frame._active_name == 'Kwai'
            assert frame.start_menu.GetString(3) == 'Kwai, aberto'
            frame.Close()

        frame.Show()
        wx.CallLater(600, check(close_whats_new))
        wx.CallLater(10000, frame.Close)
        app.MainLoop()
    if errors:
        raise SystemExit('Falhou: ' + '; '.join(errors))
    print('Menu inicial: foco após o diálogo inicial, lista, Esc da pesquisa, Enter, Ctrl+Enter, foco no player e atalhos confirmados.')


if __name__ == '__main__':
    main()
