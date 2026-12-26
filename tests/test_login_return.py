"""After a login window ends, the page goes back to what the app had open."""
from unittest.mock import Mock, patch

import pytest

from ui import app_frame
from ui.app_frame import LOGIN_CHECKS, LOGIN_LATE_CHECKS, MainFrame
from ui.shortcuts import DEFAULT_SHORTCUTS
from ui.webview_client import PLATFORM_URLS, WebViewClient

FEED = PLATFORM_URLS['TikTok']
EXPLORE = 'https://www.tiktok.com/explore'
LOGIN = 'https://www.tiktok.com/login?lang=pt'
VIDEO = 'https://www.tiktok.com/@ana/video/1234567'
ANA = 'https://www.tiktok.com/@ana'
LOADING = object()
CHECKING = 'A janela de login foi encerrada. Conferindo o login...'
CONFIRMED = 'Login no TikTok confirmado. Você voltou ao aplicativo; F6 vai para a página.'
NOT_CONFIRMED = ('Não foi possível confirmar o login no TikTok. '
                 'Use F6 para conferir na página ou Ctrl+1 para recarregar o feed.')
STILL_ASKING = ('O TikTok ainda está pedindo login. '
                'Use F6 para continuar na página ou Ctrl+1 para recarregar o feed.')


class Login:
    """The real login window code, with fake windows and timers run by hand."""

    def __init__(self, page, target=FEED):
        self.timers = []
        self.view = Mock()
        self.view.GetCurrentURL.return_value = page
        self.client = WebViewClient(self.view, 'TikTok', Mock(), Mock())
        self.client.target_url = target
        self.frame = Mock(_active_name='TikTok', _closing_app=False, _login_windows=set(),
                          clients={'TikTok': self.client}, views={'TikTok': self.view})
        self.frame.shortcuts = dict(DEFAULT_SHORTCUTS)
        self.frame._on_page.return_value = False
        for name in ('_follow_login', '_resume_after_login', '_login_unconfirmed', '_login_confirmed',
                     '_await_late_login', '_login_check_over', '_feed_shortcut'):
            method = getattr(MainFrame, name)
            setattr(self.frame, name, lambda *args, method=method, **more: method(self.frame, *args, **more))
        # What the page shows at each look; the last one stays. The first question about
        # the account, as the window opens, finds nobody logged in.
        self.accounts, self.dialogs = [None, None], [None]
        self.client.read_own_profile = lambda callback: self.answer(self.accounts, callback)
        self.client.read_dialog = lambda callback: self.answer(self.dialogs, callback)

    @staticmethod
    def answer(values, callback):
        value = values.pop(0) if len(values) > 1 else values[0]
        if value is LOADING:
            return False
        callback(value)
        return True

    def said(self):
        return [call.args[0] for call in self.frame.status.call_args_list]

    def later(self, _delay, function, *args):
        self.timers.append(lambda: function(*args))

    def run_timers(self):
        """Run what is waiting, and what that leaves waiting. Returns how many ran."""
        ran = 0
        with patch('ui.app_frame.wx.CallLater', self.later):
            while self.timers:
                self.timers.pop(0)()
                ran += 1
        return ran

    def finish(self, event, popup_page):
        handlers = {}
        popup = Mock()
        popup.GetCurrentURL.return_value = popup_page
        popup.Bind.side_effect = lambda binder, handler: handlers.__setitem__(binder, handler)
        with patch('ui.app_frame.wx.Frame') as window, patch('ui.app_frame.wx.BoxSizer'), \
                patch('ui.app_frame.wx.CallAfter', lambda function, *args: function(*args)), \
                patch('ui.app_frame.wx.CallLater', self.later):
            window.return_value.Close.side_effect = self.frame._login_windows.clear
            window.return_value.Bind.side_effect = lambda binder, handler: handlers.__setitem__(binder, handler)
            MainFrame._open_login_window(self.frame, popup)
            handlers[event](Mock())

    def close(self):
        self.finish(app_frame.EVT_WEBVIEW_WINDOW_CLOSE_REQUESTED, 'https://accounts.google.com/x')


@pytest.mark.parametrize('page, target', [(EXPLORE, FEED), (LOGIN, FEED), (EXPLORE, VIDEO)])
def test_a_login_window_back_on_tiktok_opens_what_the_app_had_open(page, target):
    login = Login(page, target)
    login.finish(app_frame.html2.EVT_WEBVIEW_LOADED, 'https://www.tiktok.com/login/callback')
    login.view.LoadURL.assert_not_called()  # the result may still be on its way to the page
    login.run_timers()
    login.view.LoadURL.assert_called_once_with(target)
    login.frame._reset_player_video.assert_called_once_with('TikTok')
    # Nothing confirmed the login, and nothing says it did.
    assert login.said()[0] == 'Conferindo o login...'
    assert CONFIRMED not in login.said()


@pytest.mark.parametrize('page', [FEED, LOGIN])
@pytest.mark.parametrize('dialog', [None, {'login': True, 'title': 'Entrar no TikTok'},
                                    {'login': False, 'title': 'Verifique que é você'}])
def test_a_page_that_may_be_finishing_the_login_is_never_loaded_again(page, dialog):
    login = Login(page)
    login.dialogs = [dialog]
    login.close()
    assert login.run_timers() == LOGIN_CHECKS + LOGIN_LATE_CHECKS
    login.view.LoadURL.assert_not_called()


def test_explore_is_kept_while_tiktok_asks_something_over_it():
    login = Login(EXPLORE)
    login.dialogs = [{'login': False, 'title': 'Verifique que é você'}]
    login.close()
    login.run_timers()
    login.view.LoadURL.assert_not_called()
    assert login.said() == [CHECKING, 'O TikTok está mostrando uma janela: “Verifique que é você”. '
                                      'Use F6 para responder na página.']


def test_an_idle_explore_page_goes_back_to_the_feed_once():
    login = Login(EXPLORE)
    login.close()
    login.run_timers()
    login.view.LoadURL.assert_called_once_with(FEED)
    assert login.said() == [CHECKING, NOT_CONFIRMED]


def test_a_login_page_that_moves_on_late_still_goes_back_to_the_feed():
    login = Login(LOGIN)
    login.close()
    login.timers.append(lambda: setattr(login.view.GetCurrentURL, 'return_value', EXPLORE))
    login.run_timers()
    login.view.LoadURL.assert_called_once_with(FEED)


def test_the_account_on_the_page_confirms_the_login_and_frees_the_feed():
    login = Login(FEED)
    login.accounts = [None, LOADING, None, ANA]
    login.close()
    login.run_timers()
    # The login is over, so loading the feed again only removes the dialog left over it.
    login.view.LoadURL.assert_called_once_with(FEED)
    assert login.said() == [CHECKING, CONFIRMED]


def test_an_account_that_shows_up_late_still_brings_the_person_back():
    login = Login(FEED)
    login.accounts = [None] * (LOGIN_CHECKS + 20) + [ANA]
    login.dialogs = [{'login': True, 'title': 'Entrar no TikTok'}]
    login.close()
    login.run_timers()
    assert login.said() == [CHECKING, STILL_ASKING, CONFIRMED]
    login.frame.focus_controls.assert_called_once_with()


@pytest.mark.parametrize('focused, active', [(Mock(), True), (None, False)])
def test_a_control_the_person_went_back_to_keeps_the_focus(focused, active):
    login = Login(FEED)
    login.accounts = [None, ANA]
    login.frame._pending_page_focus = None
    login.frame.IsActive.return_value = active  # in another program no control has the focus
    login.close()
    with patch('ui.app_frame.wx.GetApp'), patch('ui.app_frame.wx.Window.FindFocus', return_value=focused):
        login.run_timers()
    login.frame.focus_controls.assert_not_called()
    assert login.said() == [CHECKING, 'Login no TikTok confirmado.']


def test_the_page_with_the_focus_is_left_when_the_account_shows():
    login = Login(FEED)
    login.accounts = [None, ANA]
    login.frame._pending_page_focus = None
    login.close()
    with patch('ui.app_frame.wx.GetApp'), patch('ui.app_frame.wx.Window.FindFocus', return_value=login.view):
        login.run_timers()
    login.frame.focus_controls.assert_called_once_with()
    assert login.said() == [CHECKING, CONFIRMED]


SEARCH = 'https://www.tiktok.com/search/video?q=gatos'


def test_a_login_made_from_a_search_wakes_the_page_up_on_the_feed():
    login = Login(SEARCH, SEARCH)
    login.accounts = [None, ANA]
    login.client.active = False  # an empty search, or a list, silences the page
    login.frame.home.side_effect = lambda: MainFrame.home(login.frame)
    login.frame.platform_data = {'TikTok': {'is_list_mode': True}}
    login.frame._live_chat_open = False
    login.close()
    login.run_timers()
    assert login.client.active is True
    login.view.LoadURL.assert_called_once_with(FEED)
    login.frame._reset_player_video.assert_called_once_with('TikTok')
    assert login.said()[-1] == CONFIRMED


def test_a_list_opened_before_the_account_shows_is_not_left():
    login = Login(FEED)
    login.accounts = [None, ANA]
    login.client.active = False
    login.frame._pending_page_focus = None
    login.close()
    with patch('ui.app_frame.wx.GetApp'), patch('ui.app_frame.wx.Window.FindFocus', return_value=Mock()):
        login.run_timers()
    login.frame.home.assert_not_called()
    login.frame.focus_controls.assert_not_called()
    assert login.client.active is False
    assert login.said() == [CHECKING, 'Login no TikTok confirmado.']


def test_the_page_is_left_only_when_the_account_shows():
    login = Login(FEED)
    login.close()
    login.run_timers()
    login.frame.focus_controls.assert_not_called()


def test_a_feed_the_site_loaded_again_is_left_as_it_is():
    login = Login('https://www.tiktok.com/foryou?lang=pt-BR')
    login.accounts = [None, ANA]
    login.close()
    login.client.generation += 1
    login.run_timers()
    login.view.LoadURL.assert_not_called()
    assert login.said() == [CHECKING, CONFIRMED]


@pytest.mark.parametrize('page, dialog', [(LOGIN, None), (FEED, {'login': True, 'title': 'Entrar no TikTok'})])
def test_a_page_still_asking_for_the_account_is_told(page, dialog):
    login = Login(page)
    login.dialogs = [dialog]
    login.close()
    login.run_timers()
    assert login.said() == [CHECKING, STILL_ASKING]


@pytest.mark.parametrize('dialog, message', [
    ({'login': True, 'title': 'Entrar no TikTok'},
     'O TikTok ainda está pedindo login. Continue nesta página ou use Ctrl+1 para recarregar o feed.'),
    ({'login': False, 'title': 'Verifique que é você'},
     'O TikTok está mostrando uma janela: “Verifique que é você”. Responda nesta página.'),
    (None, 'Não foi possível confirmar o login no TikTok. '
           'Confira nesta página ou use Ctrl+1 para recarregar o feed.'),
])
def test_a_person_already_on_the_page_is_not_told_to_press_the_key_that_leaves_it(dialog, message):
    login = Login(FEED)
    login.dialogs = [dialog]
    login.frame._on_page.return_value = True
    login.close()
    login.run_timers()
    assert login.said() == [CHECKING, message]


def test_a_page_that_never_finishes_loading_is_told_too():
    login = Login(FEED)
    login.accounts = [LOADING]
    login.close()
    login.run_timers()
    assert login.said() == [CHECKING, NOT_CONFIRMED]


def test_a_window_the_person_closed_is_checked_without_loading_the_page_again():
    login = Login(EXPLORE)
    login.finish(app_frame.wx.EVT_CLOSE, 'https://accounts.google.com/x')
    login.frame._login_windows.clear()
    login.run_timers()
    assert login.said() == [CHECKING, NOT_CONFIRMED]
    login.view.LoadURL.assert_not_called()


def test_a_window_opened_while_logged_in_is_not_taken_for_a_login():
    login = Login(EXPLORE)
    login.accounts = [ANA]
    login.close()
    assert login.run_timers() == 0
    assert login.said() == ['A janela foi encerrada.']


def test_the_answer_is_not_spoken_over_another_platform():
    login = Login(FEED)
    login.accounts = [None, ANA]
    login.close()
    login.frame._active_name = 'Instagram'
    login.run_timers()
    assert login.said() == [CHECKING]


@pytest.mark.parametrize('change', [
    lambda login: setattr(login.client, 'target_url', VIDEO),          # the person opened a video
    lambda login: login.frame._login_windows.add(Mock()),              # another login began
    lambda login: login.frame.clients.clear(),                         # the platforms were closed
    lambda login: setattr(login.frame, '_closing_app', True),
])
def test_what_the_person_did_meanwhile_is_kept(change):
    login = Login(EXPLORE)
    login.accounts = [None, None, ANA]
    login.close()
    change(login)
    login.run_timers()
    login.view.LoadURL.assert_not_called()


@pytest.mark.parametrize('host, stays', [
    ('accounts.google.com', True), ('accounts.google.com.br', True), ('accounts.google.pt', True),
    ('accounts.google.co.uk', True), ('accounts.youtube.com', True), ('appleid.apple.com', True),
    ('accounts.google.com.example.com', False), ('accounts.google.example', False),
    ('xaccounts.google.com', False), ('example.com', False),
])
def test_only_login_addresses_open_inside_the_app(host, stays):
    client = WebViewClient(Mock(), 'TikTok', Mock(), Mock())
    client.ready = True
    event = Mock()
    event.GetURL.return_value = f'https://{host}/signin'
    with patch('link_router.open_in_default_browser') as browser:
        client._navigating(event)
    assert event.Veto.called is not stays
    assert browser.called is not stays
