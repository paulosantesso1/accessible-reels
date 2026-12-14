"""Exercise the comment ordering box on the real window without accessing any network.

Run: python -m tests.comment_order_smoke (Windows desktop required).
The page bridge is simulated; the window, controls, keyboard events, focus and
the name Windows exposes to a screen reader are real.
"""
from pathlib import Path
import tempfile
from unittest.mock import Mock, patch

import wx

from tests.player_smoke import ACC_NAME, exposed
from ui.app_frame import MainFrame

COMMENTS = [
    {'id': 'a', 'text': 'ana: primeiro', 'time': 'há 3 dias', 'likes': '5'},
    {'id': 'b', 'text': 'bia: segundo', 'time': 'há 1 hora', 'likes': '1,2 mil'},
    {'id': 'c', 'text': 'caio: sem dados'},
]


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
                except Exception:
                    import traceback
                    errors.append(traceback.format_exc())
                    frame.Close()
            return run

        def tab(shift=False):
            event = wx.KeyEvent(wx.wxEVT_CHAR_HOOK)
            event.SetKeyCode(wx.WXK_TAB)
            event.SetShiftDown(shift)
            event.SetEventObject(wx.Window.FindFocus())
            frame.GetEventHandler().ProcessEvent(event)

        def choose(index):
            frame.comment_order_choice.SetSelection(index)
            event = wx.CommandEvent(wx.wxEVT_CHOICE, frame.comment_order_choice.GetId())
            event.SetEventObject(frame.comment_order_choice)
            frame.comment_order_choice.GetEventHandler().ProcessEvent(event)

        def first():
            return frame.comments_list.GetString(0)

        def open_comments():
            frame._invoke_shortcut('select_tiktok')
            frame._result('TikTok', 'open_comments', None, {'ok': True, 'comments': COMMENTS})
            wx.CallLater(400, check(opened))

        def opened():
            # Opening still lands on the list, in the network's order.
            assert frame.activities.GetSelection() == 1
            assert wx.Window.FindFocus() is frame.comments_list
            assert status.call_args.args[0] == '3 comentários carregados.'
            assert first() == 'Comentário 1 de 3: ana: primeiro'
            assert exposed(frame.comment_order_choice, ACC_NAME) == 'Ordenar comentários:'
            # The list keeps the name that tells how to reply.
            assert exposed(frame.comments_list, ACC_NAME).startswith('Comentários do vídeo atual (')
            frame.comments_list.SetSelection(0)
            tab(shift=True)
            assert wx.Window.FindFocus() is frame.comment_order_choice
            spoken = status.call_count
            choose(1)
            assert status.call_count == spoken + 1
            assert status.call_args.args[0] == 'Comentários ordenados por mais recentes.'
            assert first() == 'Comentário 1 de 3: bia: segundo'
            # The comment that was selected is still the selected one, and the focus did not move.
            assert frame._selected_comment()['id'] == 'a'
            assert wx.Window.FindFocus() is frame.comment_order_choice
            assert 'Publicado: há 3 dias\nCurtidas: 5' in frame.comment_details_field.GetValue()
            choose(3)
            assert [item['id'] for item in frame._comment_items] == ['b', 'a', 'c']
            choose(0)
            assert [item['id'] for item in frame._comment_items] == ['a', 'b', 'c']
            assert status.call_args.args[0] == 'Comentários na ordem da rede.'
            tab()
            assert wx.Window.FindFocus() is frame.comments_list
            frame.Close()

        frame.Show()
        wx.CallLater(500, check(open_comments))
        wx.CallLater(10000, frame.Close)
        app.MainLoop()
    if errors:
        raise SystemExit('Falhou: ' + '; '.join(errors))
    print('Ordenar comentários: foco, Tab, as ordens, seleção mantida e anúncio único confirmados.')


if __name__ == '__main__':
    main()
