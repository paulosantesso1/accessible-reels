"""Ordering works on what each network shows of a comment, and invents nothing."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import wx

from ui.app_frame import MainFrame, comment_details_text
from ui.comment_sorting import (COMMENT_ORDERS, comment_age, comment_time_text, find_posted_comment, like_count,
                                order_has_data, sort_comments)

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
HOUR, DAY = 3600, 86400


@pytest.mark.parametrize('raw, seconds', [
    ('há 2 dias', 2 * DAY), ('2 dias atrás', 2 * DAY), ('2d', 2 * DAY), ('2 d', 2 * DAY), ('2d ago', 2 * DAY),
    ('1 h', HOUR), ('há 3 horas', 3 * HOUR), ('5 min', 300), ('há 1 minuto', 60), ('30 s', 30),
    ('3 sem', 21 * DAY), ('há 1 semana', 7 * DAY), ('2w', 14 * DAY),
    ('há 1 mês', 30 * DAY), ('há 5 meses', 150 * DAY), ('há 1 ano', 365 * DAY), ('2 years ago', 730 * DAY),
    ('há 2 dias (editado)', 2 * DAY), ('  Há   2   DIAS ', 2 * DAY),
    ('agora', 0), ('Agora mesmo', 0), ('just now', 0),
])
def test_relative_ages_are_read_in_portuguese_and_english(raw, seconds):
    assert comment_age(raw, NOW) == seconds


def test_dates_are_read_as_ages():
    assert comment_age('2026-12-13T12:00:00.000Z', NOW) == DAY
    assert comment_age('2026-12-13T12:00:00+00:00', NOW) == DAY
    assert comment_age('12-4', NOW) == 10 * DAY + 12 * HOUR
    assert comment_age('2025-12-14', NOW) == 365 * DAY + 12 * HOUR
    # A month-day ahead of today can only be from last year.
    assert comment_age('12-25', NOW) > 350 * DAY
    assert comment_age(int(NOW.timestamp()) - 90, NOW) == 90
    assert comment_age(str(int(NOW.timestamp() * 1000) - 90000), NOW) == 90


@pytest.mark.parametrize('raw', [None, '', '   ', 'Responder', '10 de mar.', '13-45', True, 0, 'T'])
def test_an_unreadable_date_is_unknown_instead_of_guessed(raw):
    assert comment_age(raw, NOW) is None


@pytest.mark.parametrize('raw, count', [
    ('3', 3), ('3 curtidas', 3), ('1 curtida', 1), ('12 likes', 12), ('1.234', 1234), ('1,234', 1234),
    ('1,2 mil', 1200), ('1.2K', 1200), ('15 mil', 15000), ('2 mi', 2_000_000), ('1,5M', 1_500_000),
    ('1 bi', 1_000_000_000), (7, 7), (0, 0), ('0', 0),
])
def test_like_counts_are_read_with_their_abbreviations(raw, count):
    assert like_count(raw) == count


@pytest.mark.parametrize('raw', [None, '', 'Curtir', True, -1])
def test_missing_likes_are_unknown(raw):
    assert like_count(raw) is None


COMMENTS = (
    {'id': 'a', 'text': 'ana: primeiro', 'time': 'há 3 dias', 'likes': '5'},
    {'id': 'b', 'text': 'bia: segundo', 'time': 'há 1 hora', 'likes': '1,2 mil'},
    {'id': 'c', 'text': 'caio: sem dados'},
    {'id': 'd', 'text': 'duda: terceiro', 'time': 'há 2 semanas', 'likes': '40'},
)


def ids(items):
    return [item['id'] for item in items]


@pytest.mark.parametrize('order, expected', [
    ('network', ['a', 'b', 'c', 'd']),
    ('newest', ['b', 'a', 'd', 'c']),
    ('oldest', ['d', 'a', 'b', 'c']),
    ('most_liked', ['b', 'd', 'a', 'c']),
])
def test_each_order_and_unknown_values_go_last(order, expected):
    assert ids(sort_comments(COMMENTS, order, NOW)) == expected


def test_sorting_leaves_the_original_list_alone_and_network_order_restores_it():
    original = list(COMMENTS)
    sort_comments(original, 'newest', NOW)
    assert ids(original) == ['a', 'b', 'c', 'd']
    assert ids(sort_comments(original, 'network', NOW)) == ['a', 'b', 'c', 'd']


def test_equal_values_keep_the_order_of_the_network():
    items = [{'id': str(index), 'text': 't', 'time': 'há 2 dias', 'likes': '3'} for index in range(4)]
    for order in ('newest', 'oldest', 'most_liked'):
        assert ids(sort_comments(items, order, NOW)) == ['0', '1', '2', '3']


def test_replies_stay_under_the_comment_they_answer():
    items = [
        {'id': 'a', 'text': 'ana: antigo', 'time': 'há 5 dias'},
        {'id': 'a1', 'text': '[Resposta] bia: resposta nova', 'time': 'há 1 minuto'},
        {'id': 'b', 'text': 'caio: recente', 'time': 'há 1 hora'},
        {'id': 'b1', 'text': '↳ duda: outra', 'time': 'há 4 dias'},
    ]
    assert ids(sort_comments(items, 'newest', NOW)) == ['b', 'b1', 'a', 'a1']
    assert ids(sort_comments(items, 'oldest', NOW)) == ['a', 'a1', 'b', 'b1']


def test_an_order_without_any_data_changes_nothing():
    items = [{'id': 'a', 'text': 'x'}, {'id': 'b', 'text': 'y', 'likes': '9'}]
    assert not order_has_data(items, 'newest', NOW)
    assert ids(sort_comments(items, 'newest', NOW)) == ['a', 'b']
    assert order_has_data(items, 'most_liked', NOW)
    assert ids(sort_comments(items, 'most_liked', NOW)) == ['b', 'a']


def test_details_show_only_what_the_network_showed():
    assert comment_details_text(1, 2, 'oi') == 'Comentário 1 de 2\n\noi'
    assert comment_details_text(1, 2, 'oi', 'há 2 dias', '1,2 mil') == (
        'Comentário 1 de 2\n\noi\n\nPublicado: há 2 dias\nCurtidas: 1,2 mil')
    assert comment_details_text(1, 2, 'oi', None, 0).endswith('Curtidas: 0')
    assert 'Publicado' not in comment_details_text(1, 2, 'oi', '', None)


def test_a_machine_date_is_shown_as_a_date():
    assert comment_time_text('há 2 dias') == 'há 2 dias'
    shown = comment_time_text('2026-12-13T12:00:00.000Z')
    assert len(shown) == 16 and shown[2] == '/' and shown[5] == '/'
    assert comment_time_text(None) == ''
    assert comment_time_text('3-15') == '15/3'
    assert comment_time_text('2023-3-15') == '15/3/2023'


class Frame(SimpleNamespace):
    """A MainFrame stand-in holding a real list and a real choice."""


@pytest.fixture
def frame():
    app = wx.App(clearSigInt=False)
    window = wx.Frame(None)
    frame = Frame(
        _active_name='TikTok', platform_data={'TikTok': {'comments': [dict(item) for item in COMMENTS]}},
        comments_list=wx.ListBox(window), comment_details_field=Mock(), status=Mock(),
        comment_order_choice=wx.Choice(window, choices=[label for label, _key in COMMENT_ORDERS]),
        _comment_order='network', _reply_target=None, reply_button=Mock(), comment_entry=Mock(),
    )
    for name in ('_render_comments', '_selected_comment', '_show_selected_comment', '_comment_order_changed',
                 '_set_reply_target', '_reply_to_selected'):
        setattr(frame, name, getattr(MainFrame, name).__get__(frame))
    frame.comment_order_choice.SetSelection(0)
    frame._render_comments()
    yield frame
    window.Destroy()
    app.Destroy()


def choose(frame, label):
    frame.comment_order_choice.SetStringSelection(label)
    frame._comment_order_changed()


def test_the_box_offers_the_four_orders_and_starts_on_the_networks_own(frame):
    assert frame.comment_order_choice.GetStrings() == [
        'Ordem da rede', 'Mais recentes', 'Mais antigos', 'Mais curtidos']
    assert frame.comment_order_choice.GetSelection() == 0
    assert frame.comments_list.GetString(0) == 'Comentário 1 de 4: ana: primeiro'


@pytest.mark.parametrize('label, first, message', [
    ('Mais recentes', 'bia: segundo', 'Comentários ordenados por mais recentes.'),
    ('Mais antigos', 'duda: terceiro', 'Comentários ordenados por mais antigos.'),
    ('Mais curtidos', 'bia: segundo', 'Comentários ordenados por mais curtidos.'),
])
def test_choosing_an_order_reorders_the_list_and_announces_it_once(frame, label, first, message):
    choose(frame, label)
    assert frame.comments_list.GetString(0) == 'Comentário 1 de 4: ' + first
    frame.status.assert_called_once_with(message)


def test_the_selected_comment_stays_selected_where_it_moved_to(frame):
    frame.comments_list.SetSelection(3)
    choose(frame, 'Mais antigos')
    assert frame.comments_list.GetSelection() == 0
    assert frame._selected_comment()['id'] == 'd'


def test_network_order_brings_the_original_list_back(frame):
    choose(frame, 'Mais curtidos')
    frame.status.reset_mock()
    choose(frame, 'Ordem da rede')
    assert [item['id'] for item in frame._comment_items] == ['a', 'b', 'c', 'd']
    frame.status.assert_called_once_with('Comentários na ordem da rede.')


def test_an_order_the_network_gave_no_data_for_is_not_claimed(frame):
    frame.platform_data['TikTok']['comments'] = [{'id': 'a', 'text': 'x'}, {'id': 'b', 'text': 'y'}]
    choose(frame, 'Mais recentes')
    assert [item['id'] for item in frame._comment_items] == ['a', 'b']
    frame.status.assert_called_once_with(
        'Não foi possível ordenar por mais recentes: esta rede não mostrou a data dos comentários.')


def test_nothing_loaded_is_said_plainly(frame):
    frame.platform_data['TikTok']['comments'] = []
    choose(frame, 'Mais curtidos')
    frame.status.assert_called_once_with('Nenhum comentário carregado para ordenar.')


def test_the_chosen_order_holds_when_the_comments_are_loaded_again(frame):
    choose(frame, 'Mais curtidos')
    frame.platform_data['TikTok']['comments'] = [
        {'id': 'x', 'text': 'novo', 'likes': '1'}, {'id': 'y', 'text': 'outro', 'likes': '9'}]
    frame._render_comments()
    assert [item['id'] for item in frame._comment_items] == ['y', 'x']


def test_details_of_the_selected_comment_carry_its_date_and_likes(frame):
    frame.comments_list.SetSelection(1)
    frame._show_selected_comment()
    shown = frame.comment_details_field.ChangeValue.call_args.args[0]
    assert shown.endswith('Publicado: há 1 hora\nCurtidas: 1,2 mil')


def test_a_reply_in_progress_follows_its_comment_to_the_new_position(frame):
    frame.comments_list.SetSelection(3)
    frame._reply_to_selected()
    assert frame._reply_target['index'] == 4
    frame.status.reset_mock()
    choose(frame, 'Mais antigos')
    assert frame._reply_target == {'id': 'd', 'text': 'duda: terceiro', 'index': 1}
    assert frame.comment_entry.SetName.call_args.args[0].startswith('Escrever resposta ao comentário 1: duda')
    # Still one announcement for the change of order.
    frame.status.assert_called_once_with('Comentários ordenados por mais antigos.')


def test_a_reply_to_a_comment_that_left_the_list_is_dropped(frame):
    frame.comments_list.SetSelection(0)
    frame._reply_to_selected()
    frame.platform_data['TikTok']['comments'] = [dict(COMMENTS[1])]
    frame._render_comments()
    assert frame._reply_target is None


def loaded_message(order, comments):
    frame = Mock(_active_name='TikTok', platform_data={'TikTok': {}}, _comment_order=order)
    frame._comment_items = tuple(comments)
    MainFrame._result(frame, 'TikTok', 'open_comments', None, {'ok': True, 'comments': list(comments)})
    return frame.status.call_args.args[0]


def test_loading_comments_tells_an_order_chosen_earlier():
    assert loaded_message('network', COMMENTS) == '4 comentários carregados.'
    assert loaded_message('most_liked', COMMENTS) == (
        '4 comentários carregados. Comentários ordenados por mais curtidos.')
    assert loaded_message('newest', [{'id': 'a', 'text': 'x'}]) == (
        '1 comentários carregados. Não foi possível ordenar por mais recentes: '
        'esta rede não mostrou a data dos comentários.')


def test_the_order_box_is_the_first_stop_of_the_tab_cycle():
    frame = Mock()
    controls = MainFrame._comment_focus_controls(frame)
    assert controls[:2] == (frame.comment_order_choice, frame.comments_list)


@pytest.mark.parametrize('listed, posted, expected', [
    ('eu: Oi  tudo bem', 'oi tudo bem', 0),
    ('[Resposta] eu: @ana Concordo', 'Concordo', 0),
    ('↳ eu: Concordo', 'Concordo', 0),
    ('joão: tá ok', 'ok', None),
    ('eu: Oi', '   ', None),
])
def test_posted_comment_is_found_only_by_its_whole_text(listed, posted, expected):
    assert find_posted_comment([{'id': '1', 'text': listed}], posted) == expected
