from ui.sounds import SOUND_KINDS, sound_file, sounds_directory


def test_the_first_wav_left_in_the_folder_is_the_one_played(tmp_path):
    folder = tmp_path / 'navegar'
    folder.mkdir()
    for name in ('navegar-3.wav', 'navegar-2.WAV', 'leia.txt'):
        (folder / name).write_bytes(b'')

    assert sound_file('navegar', tmp_path).name == 'navegar-2.WAV'


def test_an_empty_or_missing_folder_plays_nothing(tmp_path):
    (tmp_path / 'voltar').mkdir()

    assert sound_file('voltar', tmp_path) is None
    assert sound_file('abrir', tmp_path) is None
    assert sound_file('outro', tmp_path) is None


def test_every_kind_ships_with_a_sound():
    for kind in SOUND_KINDS:
        assert sound_file(kind, sounds_directory()) is not None, kind


# Where the search and list sounds play. play() itself is silent under pytest,
# so these watch the calls instead of the speakers.
from unittest.mock import Mock, patch

from tiktok.search import SearchResult
from ui.app_frame import MainFrame


def results(count):
    return [{'url': f'https://www.tiktok.com/@a/video/{i}', 'author': '@a', 'description': f'Vídeo {i}'}
            for i in range(1, count + 1)]


def on_list_screen(frame):
    frame.activities.GetSelection.return_value = 2
    for name in ('_list_on_screen', '_list_news', '_give_up_unopened_list'):
        setattr(frame, name, (lambda method: lambda *args: method(frame, *args))(getattr(MainFrame, name)))


def test_opening_the_search_plays_its_sound():
    frame = Mock(_active_name='TikTok', auto_scroll_enabled=False)
    frame._tiktok_follow_verification_active.return_value = False
    with patch('ui.app_frame.play_sound') as play:
        MainFrame.dispatch(frame, 'search')
    play.assert_called_once_with('pesquisar')


def test_the_list_sound_plays_once_when_the_search_list_opens():
    worker = Mock(limit=150, shown=0)
    frame = Mock(_active_name='TikTok', _closing_app=False, _library_worker=worker,
                 platform_data={'TikTok': {'results': ()}})
    on_list_screen(frame)
    # The focus is in the search field, where Enter was pressed.
    with patch('ui.search_panel.play_sound') as play, \
         patch('ui.search_panel.wx.Window.FindFocus', return_value=None):
        MainFrame._search_update(frame, worker, 'TikTok', results(20), False)
        MainFrame._search_update(frame, worker, 'TikTok', results(40), True)
    play.assert_called_once_with('lista')


def test_the_list_sound_plays_when_the_liked_videos_open_and_not_for_an_empty_list():
    import time
    for count, sounds in ((60, ['lista']), (0, [])):
        worker = Mock(created=time.monotonic())
        frame = Mock(_active_name='TikTok', _closing_app=False, _library_worker=worker,
                     platform_data={'TikTok': {}}, _results=(), clients={'TikTok': Mock()})
        on_list_screen(frame)
        with patch('ui.app_frame.play_sound') as play:
            MainFrame._library_update(frame, worker, 'TikTok', 'liked', results(count), True)
        assert [call.args[0] for call in play.call_args_list] == sounds


def test_the_list_sound_plays_for_results_read_on_the_visible_page():
    frame = Mock(_active_name='TikTok', platform_data={'TikTok': {}}, clients={'TikTok': Mock()})
    frame._restore_fields.side_effect = lambda: setattr(frame, '_results', frame.platform_data['TikTok']['results'])
    with patch('ui.app_frame.play_sound') as play:
        MainFrame._result(frame, 'TikTok', 'collect_search_results', None, {'ok': True, 'results': results(2)})
    play.assert_called_once_with('lista')
