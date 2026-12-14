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
