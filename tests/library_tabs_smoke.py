"""Walk the Player's tabs on the real window without accessing any network.

Run: python -m tests.library_tabs_smoke (Windows desktop required).
The page bridge and the hidden list page are simulated; the window, the tabs,
the screens and the focus are real.
"""
import ctypes
import ctypes.wintypes as wintypes
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

import wx

from ui.app_frame import MainFrame
from ui.player_panel import TAB_SETTLE_MS
from ui.webview_client import WebViewClient


WM_KEYDOWN, VK_LEFT, VK_RIGHT = 0x0100, 0x25, 0x27


def videos(count):
    return [{'url': f'https://www.tiktok.com/@a/video/{1000 + i}', 'author': '@a', 'description': f'v{i}'}
            for i in range(count)]


def client(*_args, **_kwargs):
    return Mock(spec=WebViewClient, pending=None, active=True, ready=True, after_load=None,
                read_own_profile=Mock(side_effect=lambda callback: callback('https://www.tiktok.com/@ana') or True))


def main():
    app = wx.App(False)
    errors = []
    with patch('ui.app_frame.webview_profile_path', return_value=Path(tempfile.mkdtemp())), \
         patch('ui.app_frame.can_self_update', return_value=False), \
         patch('ui.app_frame.has_seen_current_release', return_value=True), \
         patch('ui.app_frame.take_whats_new', return_value=None), \
         patch('video_download.auto_update_ytdlp'), \
         patch('ui.app_frame.WebViewClient', side_effect=client), \
         patch('ui.background_library.BackgroundLibrary') as worker_class, \
         patch('ui.player_panel.save_download_settings'), \
         patch.object(MainFrame, 'status') as status:
        worker_class.side_effect = lambda *args, **kwargs: Mock(created=0)
        frame = MainFrame()
        frame.interface_hidden = False
        tabs, results = frame.player_tabs, frame.results_list

        def key(code):
            event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
            event.SetKeyCode(code)
            event.SetEventObject(wx.Window.FindFocus())
            frame.GetEventHandler().ProcessEvent(event)

        def arrow(*codes):
            """The real key, so that the native tab control moves by itself."""
            for code in codes:
                ctypes.windll.user32.PostMessageW(wintypes.HWND(tabs.GetHandle()), WM_KEYDOWN, code, 0)

        def on_screen(*controls):
            return [control.IsShownOnScreen() for control in controls]

        def loaded(kind, count):
            frame._library_update(frame._library_worker, 'TikTok', kind, videos(count), True)

        def start():
            assert not tabs.IsShownOnScreen()  # the start menu has no tabs
            frame._invoke_shortcut('select_tiktok')

        def feed():
            assert on_screen(tabs, frame.description_link) == [True, True]
            tabs.SetFocus()
            arrow(VK_RIGHT)

        def liked_loading():
            assert wx.Window.FindFocus() is tabs and tabs.GetSelection() == 1
            assert status.call_args.args[0] == 'Carregando seus vídeos curtidos do TikTok...'
            # The tab holds the list, and nothing of the search.
            assert on_screen(tabs, results) == [True, True]
            assert not any(on_screen(frame.query_label, frame.query_field, frame.load_more_button,
                                     frame.feed_button, frame.description_link))
            loaded('liked', 12)
            assert wx.Window.FindFocus() is tabs
            assert 'Seta para baixo entra na lista' in status.call_args.args[0]
            key(wx.WXK_DOWN)
            assert wx.Window.FindFocus() is results and results.GetCount() == 12
            key(wx.WXK_UP)
            assert wx.Window.FindFocus() is tabs
            key(wx.WXK_TAB)
            assert wx.Window.FindFocus() is results
            key(wx.WXK_TAB)
            assert wx.Window.FindFocus() is tabs
            arrow(VK_RIGHT)

        def favorites():
            assert wx.Window.FindFocus() is tabs and tabs.GetSelection() == 2
            assert results.GetName() == 'Vídeos favoritos' and results.GetCount() == 0
            loaded('favorites', 2)
            frame._invoke_shortcut('search')
            # The search is a screen of its own: no tabs, and not the tab's videos.
            assert on_screen(tabs, results, frame.query_field) == [False, False, True]
            assert wx.Window.FindFocus() is frame.query_field
            frame.return_to_results()
            assert on_screen(tabs, results, frame.query_field) == [True, True, False]
            assert tabs.GetSelection() == 2 and wx.Window.FindFocus() is results
            key(wx.WXK_UP)
            frame.toggle_interface()
            assert not any(on_screen(tabs, results))
            frame.toggle_interface()
            assert wx.Window.FindFocus() is tabs
            arrow(VK_LEFT, VK_LEFT)

        def feed_again():
            assert on_screen(tabs, results, frame.description_link) == [True, False, True]
            assert wx.Window.FindFocus() is tabs and tabs.GetSelection() == 0
            frame.description_link.SetFocus()
            frame._invoke_shortcut('open_liked')
            # Asked for by its shortcut, the list itself gets the focus.
            assert wx.Window.FindFocus() is results and tabs.GetSelection() == 1

        def passing_through():
            frame.home()
            tabs.SetFocus()
            worker_class.reset_mock()
            arrow(VK_RIGHT, VK_RIGHT)

        def stopped_at_favorites():
            # Liked was only passed through; favorites, read to its end before, comes back as it was.
            worker_class.assert_not_called()
            assert tabs.GetSelection() == 2 and results.GetCount() == 2
            assert wx.Window.FindFocus() is tabs
            key(wx.WXK_RETURN)
            assert wx.Window.FindFocus() is results  # Enter goes into the list, loading nothing
            worker_class.assert_not_called()
            frame._invoke_shortcut('select_instagram')

        def other_platform():
            assert on_screen(tabs, results, frame.description_link) == [True, False, True]
            assert tabs.GetSelection() == 0
            wx.CallLater(1000, frame.Close)

        steps = [start, feed, liked_loading, favorites, feed_again, passing_through, stopped_at_favorites,
                 other_platform]

        def run():
            try:
                steps.pop(0)()
            except Exception:
                import traceback
                errors.append(traceback.format_exc())
                frame.Close()
                return
            if steps:
                # Longer than a tab takes to open once the person stays on it.
                wx.CallLater(TAB_SETTLE_MS + 400, run)

        frame.Show()
        wx.CallLater(500, run)
        app.MainLoop()
    if errors:
        raise SystemExit('\n'.join(errors))
    print('Guias: OK')


if __name__ == '__main__':
    main()
