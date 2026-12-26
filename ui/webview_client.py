"""Asynchronous commands scoped to one embedded page and one navigation."""
from __future__ import annotations

import json
import re
import math
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import wx
import wx.html2 as html2

from ui import webview_native
from ui.video_link import parse_video_link
from app_logging import get_logger

# TikTok sends a logged-out visitor of its home page to /explore, a grid where
# no video control works; /foryou always opens the feed.
PLATFORM_URLS = {'TikTok': 'https://www.tiktok.com/foryou', 'Instagram': 'https://www.instagram.com/reels/', 'YouTube': 'https://www.youtube.com/shorts/', 'Kwai': 'https://www.kwai.com/'}
ACTIONS = {'next', 'previous', 'toggle', 'play', 'seek', 'author', 'description', 'copy_link',
           'refresh_info', 'volume_up', 'volume_down', 'speed_up', 'speed_down', 'toggle_mute', 'comments',
           'close_comments', 'toggle_like', 'toggle_favorite', 'toggle_follow', 'not_interested',
           'profile_follow', 'collect_search_results', 'download_link', 'diagnostics', 'own_profile', 'library_step', 'search_step',
           'post_comment', 'toggle_live_chat', 'read_live_chat', 'open_video'}
# Clicks and key presses a page may ask for in one command. Replying opens the
# comments (twice when the button first closes a panel left open), may expand two
# threads, then presses Responder, the field, Publicar and the close button.
# Reading the comments opens and closes the panel the same way and opens up to
# eight "Ver respostas", so the replies are listed too.
MAX_CLICKS = 4
MAX_CLICKS_BY_ACTION = {'post_comment': 8, 'comments': 11}
# Reading scrolls the whole list, and a reply scrolls it again to find its comment.
ACTION_TIMEOUT_MS = {'comments': 40000, 'post_comment': 60000}
# Longest comment any supported network accepts; anything longer is refused before typing.
MAX_COMMENT_LENGTH = 10000
logger = get_logger()
# Commands the app starts by itself right after a page loads. If the platform
# immediately re-navigates to the same page, they are simply run again on the
# new document instead of being reported to the user as a failure.
# Post-load steps the app runs by itself. A profile or search page that the site
# loads again at the same address would otherwise cancel reading its videos.
AUTOMATIC_ACTIONS = {'play', 'refresh_info', 'collect_search_results'}
MAX_AUTOMATIC_REARMS = 2
# A load error saying the navigation was "aborted" only means that another
# navigation replaced it. It is a failure only if no page loads afterwards.
ABORT_GRACE_MS = 4000
# A refused result is loaded again after this long. TikTok refuses its video
# pages for tens of seconds after a burst of requests, so retrying it at once
# only lands inside the same refusal.
RESULT_RETRY_MS = 1200
TIKTOK_VIDEO_RETRY_MS = 20000
# Instagram answers an unknown route with a 404 page titled "Page não está
# disponível" / "Page isn't available". Right after a login the site itself can
# redirect there; the app then returns to the Reels instead of leaving the user
# on a page without video.
INSTAGRAM_UNAVAILABLE_SCRIPT = (
    "/(n[\u00e3a]o est[\u00e1a] dispon[\u00edi]vel|isn['\u2019]t available|is not available"
    "|no est[\u00e1a] disponible)/i.test(document.title || '') && !document.querySelector('video')"
)


def belongs_to_platform(url, platform):
    try:
        parsed = urlsplit(url)
        if platform == 'TikTok':
            domain = 'tiktok.com'
            allowed_hosts = [domain, 'www.' + domain, 'm.' + domain, 'live.' + domain]
        elif platform == 'YouTube':
            domain = 'youtube.com'
            allowed_hosts = [domain, 'www.' + domain, 'm.' + domain]
        elif platform == 'Kwai':
            domain = 'kwai.com'
            allowed_hosts = [domain, 'www.' + domain, 'm.' + domain]
        else:
            domain = 'instagram.com'
            allowed_hosts = [domain, 'www.' + domain, 'm.' + domain]
        return (parsed.scheme == 'https' and parsed.hostname in allowed_hosts
                and not parsed.username and not parsed.password and parsed.port in (None, 443))
    except ValueError:
        return False


# Google may pass a login through the country's address and through YouTube's.
LOGIN_HOSTS = {'accounts.google.com', 'accounts.youtube.com', 'appleid.apple.com', 'facebook.com', 'www.facebook.com'}
GOOGLE_COUNTRY_LOGIN = re.compile(r'accounts\.google\.(?:com?\.)?[a-z]{2}')


def is_login_host(host):
    """Whether a page outside the platform is part of logging in to it."""
    return host in LOGIN_HOSTS or GOOGLE_COUNTRY_LOGIN.fullmatch(host) is not None


def is_tiktok_live_url(url):
    """Whether the page is a live stream; the same rule as isLivePage in tiktok.js."""
    if not isinstance(url, str) or not belongs_to_platform(url, 'TikTok'):
        return False
    parsed = urlsplit(url)
    path = parsed.path.lower()
    return (parsed.hostname == 'live.tiktok.com' or path == '/live' or path.startswith('/live/')
            or re.fullmatch(r'/@[^/]+/live/?', path) is not None)


def same_page_target(url, expected_url):
    """Compare a loaded top-level page with an exact callback destination."""
    try:
        current = urlsplit(url)
        expected = urlsplit(expected_url)
        current_host = (current.hostname or '').removeprefix('www.').removeprefix('m.')
        expected_host = (expected.hostname or '').removeprefix('www.').removeprefix('m.')
        current_path = current.path.rstrip('/').casefold()
        expected_path = expected.path.rstrip('/').casefold()
        return (current.scheme == expected.scheme == 'https' and current_host == expected_host
                and current_path == expected_path and not current.username and not current.password)
    except (TypeError, ValueError):
        return False


# The first document of a new view has no storage to read: it starts quiet until
# the app writes the choice there.
QUIET_START = """try {
  if (window === top && sessionStorage.getItem('accessible-reels-quiet') === null)
    sessionStorage.setItem('accessible-reels-quiet', '1');
} catch (_) {}"""
# Asking for playback or for another video ends the silence of a listing page.
PLAYBACK_ACTIONS = {'play', 'toggle', 'next', 'previous', 'open_video'}


def scripts_for(platform):
    root = Path(__file__).with_name('web_scripts')
    if platform == 'TikTok':
        domain = 'tiktok.com'
    elif platform == 'YouTube':
        domain = 'youtube.com'
    elif platform == 'Kwai':
        domain = 'kwai.com'
    else:
        domain = 'instagram.com'
    source = '\n'.join((root / name).read_text(encoding='utf-8') for name in
                       ('transport.js', 'audio_guard.js', 'media_capture.js', platform.lower() + '.js'))
    return f"if (window === top && ['{domain}', 'www.{domain}', 'm.{domain}'].includes(location.hostname)) {{\n{source}\n}}"


class WebViewClient:
    def __init__(self, view, platform, on_loaded, on_error, *, prelude='', before_load=None, quiet=False):
        self.view, self.platform = view, platform
        self.prelude = QUIET_START + '\n' + prelude if quiet else prelude
        # Whether this page was opened only to list videos, and so must not play.
        self.quiet = quiet
        self._quiet_used = quiet
        self.before_load = before_load
        self.on_loaded, self.on_error = on_loaded, on_error
        self.generation = 0
        self.pending = None
        self.alive = True
        self.ready = False
        self.active = True
        self.target_url = PLATFORM_URLS[platform]
        self.after_load = None
        self._after_load_expected_url = None
        self._after_load_unexpected = None
        self._retry_url = None
        self._retry_after_load = None
        self._retry_expected_url = None
        self._retry_unexpected = None
        self._retry_attempted = False
        self._last_after_load = None
        self._rearms = 0
        self._abort_watch = None
        self._unavailable_recovered = False
        self.on_notice = None
        view.Bind(wx.PyEventBinder(html2.wxEVT_WEBVIEW_CREATED, 1), self._created)
        view.Bind(html2.EVT_WEBVIEW_NAVIGATING, self._navigating)
        view.Bind(html2.EVT_WEBVIEW_LOADED, self._loaded)
        view.Bind(html2.EVT_WEBVIEW_ERROR, self._error)
        view.Bind(html2.EVT_WEBVIEW_SCRIPT_MESSAGE_RECEIVED, self._message)

    def initialize(self):
        """Install scripts after Create; some wx builds emit CREATED before Python binds."""
        if self.ready or getattr(self, '_initialized', False):
            return
        if self.before_load:
            self.before_load()
        if not self.view.AddScriptMessageHandler('reelsHost') or not self.view.AddUserScript(
                self.prelude + '\n' + scripts_for(self.platform)):
            self.on_error('Não foi possível preparar os controles da página.')
            return
        self._initialized = True
        self.view.LoadURL(self.target_url)

    def _created(self, event):
        self.initialize()

    def _navigating(self, event):
        # Iframes must not invalidate the command running in the top document.
        if not event.IsTargetMainFrame():
            event.Skip()
            return
        url = event.GetURL() if hasattr(event, 'GetURL') else ''
        if self.ready and url and url != 'about:blank':
            from link_router import open_in_default_browser
            parsed_host = urlsplit(url).hostname or ''
            if not belongs_to_platform(url, self.platform) and not is_login_host(parsed_host):
                logger.info('External link intercepted in webview: platform=%s url=%s', self.platform, url)
                if hasattr(event, 'Veto'):
                    event.Veto()
                open_in_default_browser(url)
                return
        if (self.after_load and self._after_load_expected_url
                and not same_page_target(event.GetURL(), self._after_load_expected_url)):
            unexpected = self._after_load_unexpected
            self.after_load = None
            self._after_load_expected_url = None
            self._after_load_unexpected = None
            self._retry_url = None
            self._retry_after_load = None
            self._retry_expected_url = None
            self._retry_unexpected = None
            if unexpected:
                wx.CallAfter(unexpected, event.GetURL())
        self.generation += 1
        self.ready = False
        logger.info('Main navigation: platform=%s destination=%s action=%s',
                    self.platform, event.GetURL(), self.pending.get('action') if self.pending else None)
        # Invalidate immediately, but deliver cancellation after the native
        # navigation event. Its callback may navigate back to the video.
        pending, self.pending = self.pending, None
        if pending:
            pending['timer'].Stop()
            if self._rerun_after_same_page_navigation(pending, event.GetURL()):
                wx.CallAfter(lambda: pending['callback']({'ok': False, 'ignored': True}) if self.alive else None)
            else:
                wx.CallAfter(lambda: pending['callback']({
                    'ok': False, 'error': 'A página mudou. Confira o vídeo antes de repetir a ação.'
                }) if self.alive else None)
        event.Skip()

    def _rerun_after_same_page_navigation(self, pending, destination):
        """True when an automatic command was cut short by a re-navigation to the same page."""
        action = pending.get('action')
        if action not in AUTOMATIC_ACTIONS:
            return False
        if not (same_page_target(destination, self.target_url)
                or same_page_target(destination, self.view.GetCurrentURL())):
            return False
        if action == 'refresh_info':
            # The next load reports readiness again and refreshes the details.
            return True
        if self._last_after_load is None or self._rearms >= MAX_AUTOMATIC_REARMS:
            return False
        self._rearms += 1
        self.after_load = self._last_after_load
        logger.info('Re-running post-load step after same-page navigation: platform=%s action=%s',
                    self.platform, action)
        return True

    def _check_unavailable_page(self, generation):
        """Leave an Instagram 404 page that the site, not the user, navigated to."""
        current_url = self.view.GetCurrentURL()
        if (self.platform != 'Instagram' or self._unavailable_recovered
                or same_page_target(current_url, self.target_url)):
            return

        def checked(value, error):
            if (value is not True or error or not self.alive or generation != self.generation
                    or self._unavailable_recovered):
                return
            self._unavailable_recovered = True
            logger.warning('Instagram unavailable page after a site navigation: current=%s target=%s',
                           self.view.GetCurrentURL(), self.target_url)
            self.navigate(PLATFORM_URLS[self.platform])
            # navigate() resets the guard for user navigations; keep it for this recovery.
            self._unavailable_recovered = True
            if self.on_notice:
                self.on_notice('O Instagram abriu uma página indisponível. Voltando aos Reels...')

        webview_native.evaluate(self.view, INSTAGRAM_UNAVAILABLE_SCRIPT, checked)

    def _stop_abort_watch(self):
        if self._abort_watch:
            self._abort_watch.Stop()
            self._abort_watch = None

    def _loaded(self, event):
        # wxWebViewEdge does not populate IsTargetMainFrame on LOADED events.
        # The evaluation below always checks the current top document.
        if not self.alive or not belongs_to_platform(self.view.GetCurrentURL(), self.platform):
            return
        generation = self.generation
        self._check_unavailable_page(generation)
        def checked(value, error):
            if not self.alive or generation != self.generation:
                return
            document_ready = value is True and not error
            if (document_ready and self.after_load and self._after_load_expected_url
                    and not same_page_target(self.view.GetCurrentURL(), self._after_load_expected_url)):
                logger.info(
                    'Ignoring loaded event before checked destination: platform=%s current=%s expected=%s',
                    self.platform, self.view.GetCurrentURL(), self._after_load_expected_url,
                )
                return
            was_ready = self.ready
            self.ready = document_ready
            if self.ready:
                self._stop_abort_watch()
                self.set_active(self.active)
                if self._quiet_used:
                    self._write_quiet(apply=True)
                if not was_ready:
                    self.on_loaded()
                self._retry_url = None
                self._retry_after_load = None
                self._retry_expected_url = None
                self._retry_unexpected = None
                if self.after_load:
                    callback, self.after_load = self.after_load, None
                    self._last_after_load = callback
                    self._after_load_expected_url = None
                    self._after_load_unexpected = None
                    wx.CallAfter(lambda: callback() if self.alive and generation == self.generation else None)
        webview_native.evaluate(self.view, self._prepare_script() +
                                "Boolean(window.__accessibleIsReady?.())", checked)

    def _prepare_script(self):
        # Login redirects can replace the document. Repair a missing bridge in
        # the current top document, without relying on a cached readiness flag.
        return ("if (!window.__accessibleIsReady?.()) {\n" + scripts_for(self.platform) +
                "\n}\n")

    def _error(self, event):
        if event.GetTarget() not in ('', '_self', '_top'):
            return
        logger.warning('WebView navigation error: platform=%s url=%s code=%s detail=%s current=%s',
                       self.platform, event.GetURL(), event.GetInt(), event.GetString(),
                       self.view.GetCurrentURL())
        # WebView2 can report a late navigation/resource failure after the top
        # document is already interactive. At that point the bridge is usable;
        # treating the event as a page failure would cancel an in-flight social
        # action and reload a page that is working.
        current_url = self.view.GetCurrentURL()
        if self.ready and belongs_to_platform(current_url, self.platform):
            logger.info(
                'Ignoring WebView load error after page became ready: platform=%s current=%s target=%s',
                self.platform, current_url, event.GetTarget(),
            )
            return
        detail = event.GetString()
        if isinstance(detail, str) and 'CONNECTION_ABORTED' in detail:
            generation = self.generation
            logger.info('Ignoring aborted navigation superseded by another: platform=%s current=%s',
                        self.platform, current_url)
            self._stop_abort_watch()
            self._abort_watch = wx.CallLater(ABORT_GRACE_MS, self._aborted_without_load, generation, event.GetTarget())
            return
        self._fail_load(event.GetTarget())

    def _aborted_without_load(self, generation, target):
        self._abort_watch = None
        if self.alive and generation == self.generation and not self.ready:
            self._fail_load(target)

    def _fail_load(self, target):
        # A platform can transiently reject a direct video URL immediately
        # after search. Retry that one explicit result navigation once,
        # retaining its callback and result list on every supported network.
        if self._retry_url and not self._retry_attempted:
            self._retry_attempted = True
            url, after_load = self._retry_url, self._retry_after_load
            expected_url, unexpected = self._retry_expected_url, self._retry_unexpected
            retry_generation = self.generation
            logger.warning('WebView load error: platform=%s; retrying result navigation once', self.platform)
            def retry():
                # Back on the list (an inactive page), the video given up on stays given up.
                if (self.alive and self.active and self.generation == retry_generation
                        and self._retry_url == url and not self.ready):
                    self.generation += 1
                    self.ready = False
                    self._cancel('Navegação repetida após falha temporária.')
                    self.after_load = after_load
                    self._after_load_expected_url = expected_url
                    self._after_load_unexpected = unexpected
                    self.view.LoadURL(url)
            delay = RESULT_RETRY_MS
            if self.platform == 'TikTok' and '/video/' in url:
                delay = TIKTOK_VIDEO_RETRY_MS
                if self.on_notice:
                    self.on_notice(f'O TikTok recusou abrir o vídeo agora. Tentando de novo em '
                                   f'{delay // 1000} segundos.')
            wx.CallLater(delay, retry)
            return
        # Clear failed-navigation state before notifying callers, which can
        # synchronously start a recovery navigation with its own callback.
        pending, self.pending = self.pending, None
        self.after_load = None
        self._after_load_expected_url = None
        self._after_load_unexpected = None
        self._retry_url = None
        self._retry_after_load = None
        self._retry_expected_url = None
        self._retry_unexpected = None
        logger.warning('WebView load error: platform=%s target=%s', self.platform, target)
        refused_video = self.platform == 'TikTok' and '/video/' in (self.target_url or '')
        if pending:
            pending['timer'].Stop()
            pending['callback']({'ok': False, 'error': 'Falha ao carregar a página. Tente recarregar.'})
            return
        if refused_video:
            self.on_error('O TikTok continua recusando abrir este vídeo. Isso costuma passar em um minuto; '
                          'tente de novo depois ou abra outro.')
            return
        self.on_error('A plataforma recusou carregar esta página. Tente outro resultado ou recarregue.')

    def navigate(self, url, after_load=None, *, expected_url=None, on_unexpected=None, quiet=False):
        if not belongs_to_platform(url, self.platform):
            platform, url = parse_video_link(url)
            if platform != self.platform:
                raise ValueError('Destino não pertence à rede selecionada.')
        self.quiet = quiet
        self._quiet_used = self._quiet_used or quiet
        if self._quiet_used:
            # The page being left is only ever silenced, never woken up, here.
            self._write_quiet(apply=quiet)
        logger.info('Page requested by the application: platform=%s', self.platform)
        # Invalidate old callbacks immediately, before the native navigation event.
        self.generation += 1
        self.ready = False
        self._cancel('Navegação solicitada; o comando anterior foi encerrado.')
        self.target_url = url
        self.after_load = after_load
        self._after_load_expected_url = expected_url
        self._after_load_unexpected = on_unexpected
        self._retry_url = url
        self._retry_after_load = after_load
        self._retry_expected_url = expected_url
        self._retry_unexpected = on_unexpected
        self._retry_attempted = False
        self._last_after_load = None
        self._rearms = 0
        self._unavailable_recovered = False
        self._stop_abort_watch()
        self.view.LoadURL(url)

    def open_video(self, url, after_load=None):
        """Open a TikTok video inside the page already loaded, loading its address only if that fails.

        TikTok refuses a run of /video/ documents loaded in a row for tens of
        seconds; its own router fetches only the video's data and is not refused.
        """
        current = self.view.GetCurrentURL() if self.alive else ''
        if (self.platform != 'TikTok' or not self.alive or not self.ready or not self.active
                or self.pending or not belongs_to_platform(current, 'TikTok')):
            self.navigate(url, after_load)
            return
        generation = self.generation
        self.target_url = url

        def opened(result):
            if not self.alive:
                return
            if self.generation != generation:
                # A new document replaced the page meanwhile. When it is still this
                # video's, the usual step after its load starts it.
                if self.target_url == url and after_load and not self.after_load:
                    self.after_load = after_load
                return
            if isinstance(result, dict) and result.get('ok') and result.get('opened'):
                logger.info('Video opened inside the page: platform=%s', self.platform)
                if after_load:
                    after_load()
                return
            logger.info('Video not drawn inside the page; loading its address: platform=%s error=%s',
                        self.platform, isinstance(result, dict) and bool(result.get('error')))
            self.navigate(url, after_load)

        self.execute('open_video', url, opened)

    def set_active(self, active):
        self.active = active
        if self.alive and self.ready:
            self.view.RunScriptAsync(f'window.__accessibleSetActive?.({json.dumps(active)});')

    def _write_quiet(self, apply):
        if not self.alive or not belongs_to_platform(self.view.GetCurrentURL(), self.platform):
            return
        value = int(self.quiet)
        script = f"try {{ sessionStorage.setItem('accessible-reels-quiet', '{value}'); }} catch (_) {{}}"
        if apply:
            script += f" window.__accessibleSetQuiet?.({json.dumps(self.quiet)});"
        self.view.RunScriptAsync(script)

    def end_quiet(self):
        """Let the page play again: the user asked for a video or went into the page."""
        if self.quiet:
            self.quiet = False
            self._write_quiet(apply=True)

    def read_position(self, callback):
        """Read where the video is without entering the command queue.

        A slider asks for this just by taking the focus; going through execute()
        would make a shortcut pressed right after it wait or be refused.
        The callback gets the page's answer, or None when there is none.
        """
        if not self.alive or not self.ready or not self.active \
                or not belongs_to_platform(self.view.GetCurrentURL(), self.platform):
            return False
        generation = self.generation
        def completed(value, error):
            if self.alive and generation == self.generation:
                callback(value if isinstance(value, dict) and not error else None)
        webview_native.evaluate(self.view, 'window.__accessiblePosition?.() ?? null', completed)
        return True

    def read_own_profile(self, callback):
        """Read the logged-in account's profile address from the page already open.

        Outside the command queue, so a list can be asked for while another
        command runs. The callback gets the address, or None when the page does
        not tell it. False when there is no page to ask.
        """
        if not self.alive or not self.ready or not belongs_to_platform(self.view.GetCurrentURL(), self.platform):
            return False
        def completed(value, error):
            if self.alive:
                callback(value if isinstance(value, str) and not error
                         and belongs_to_platform(value, self.platform) else None)
        webview_native.evaluate(self.view, 'window.__accessibleOwnProfile?.() ?? null', completed)
        return True

    def read_dialog(self, callback):
        """Read which dialog covers the page, outside the command queue as above.

        The callback gets {login, title}, or None when nothing covers it.
        """
        if not self.alive or not self.ready or not belongs_to_platform(self.view.GetCurrentURL(), self.platform):
            return False
        def completed(value, error):
            if self.alive:
                callback(value if isinstance(value, dict) and not error else None)
        webview_native.evaluate(self.view, 'window.__accessibleDialog?.() ?? null', completed)
        return True

    def execute(self, action, argument, callback):
        if self.alive and not self.active and belongs_to_platform(self.view.GetCurrentURL(), self.platform):
            # The list of results is on screen; no video is open yet.
            callback({'ok':False, 'error':'Nenhum vídeo aberto. Abra um da lista com Enter ou abra a rede de novo para voltar ao feed.'})
            return
        if not self.alive or not self.active or not belongs_to_platform(self.view.GetCurrentURL(), self.platform):
            callback({'ok':False, 'error':'Abra a rede selecionada e aguarde a página carregar.'})
            return
        if self.pending:
            callback({'ok':False, 'ignored':True})
            return
        if action not in ACTIONS:
            raise ValueError('Comando desconhecido')
        if action in PLAYBACK_ACTIONS:
            self.end_quiet()
        token = uuid.uuid4().hex
        generation = self.generation
        self.pending = {'token':token, 'callback':callback, 'clicks':set(), 'action':action}
        if action == 'post_comment' and isinstance(argument, dict) and isinstance(argument.get('text'), str):
            self.pending['approved_text'] = argument['text']
        timeout_ms = ACTION_TIMEOUT_MS.get(action, 20000)
        self.pending['timer'] = wx.CallLater(timeout_ms, self._timeout, token)
        arguments = json.dumps([action, argument, token, self.platform.lower()], ensure_ascii=True)
        def completed(value, error):
            if not self.alive or generation != self.generation or not self.pending or self.pending['token'] != token:
                return
            self.ready = isinstance(value, dict) and not error
            self._finish(value if isinstance(value, dict) and not error else
                         {'ok':False, 'error':error or 'Resposta inválida da página.'})
        expression = (self._prepare_script() +
                      f'window.__accessibleRun(...{arguments})')
        webview_native.evaluate(self.view, expression, completed)

    def _finish(self, value):
        pending, self.pending = self.pending, None
        if pending:
            pending['timer'].Stop()
            pending['callback'](value)

    def _cancel(self, message):
        self._finish({'ok':False, 'error':message})

    def _timeout(self, token):
        if self.pending and self.pending['token'] == token:
            logger.warning('WebView command timed out: platform=%s action=%s', self.platform, self.pending['action'])
            self.ready = False
            # Destroy the document's promise chain to prevent a late social action.
            self.view.LoadURL(self.view.GetCurrentURL())
            self._cancel('A rede não respondeu a tempo. A página foi recarregada; confira o estado antes de repetir.')

    def _message(self, event):
        event.Skip()
        url = event.GetURL() or (self.view.GetCurrentURL() if hasattr(self.view, 'GetCurrentURL') else '')
        if not self.alive or not self.active or not belongs_to_platform(url, self.platform):
            return
        try:
            value = json.loads(event.GetString())
            message_type = value.get('type')
            if message_type == 'live_chat':
                text = value.get('text')
                handler = getattr(self, 'on_live_chat', None)
                if text and handler:
                    handler(text)
                return
            if not self.pending:
                return
            if message_type not in ('click', 'key', 'text') or value.get('token') != self.pending['token']:
                return

            if message_type == 'text':
                self._type_text(value)
                return
            identifier = value.get('id')
            if type(identifier) is not int or identifier in self.pending['clicks']:
                return
            if message_type == 'click':
                x, y = value.get('x'), value.get('y')
                width, height = self.view.GetClientSize()
                if any(type(n) not in (float, int) or not math.isfinite(n) for n in (x, y)) or not (0 <= x < width and 0 <= y < height):
                    return
            else:
                # Only the "next"/"previous" fallback dispatches real key
                # presses, and only these two: keep the channel narrow.
                key = value.get('key')
                if key not in ('ArrowDown', 'ArrowUp') or self.pending['action'] not in ('next', 'previous'):
                    return
            if len(self.pending['clicks']) >= MAX_CLICKS_BY_ACTION.get(self.pending['action'], MAX_CLICKS):
                return
        except (TypeError, ValueError, AttributeError):
            return
        if self.pending['action'] == 'toggle_follow' and isinstance(value.get('follow_diagnostic'), dict):
            diagnostic = value['follow_diagnostic']
            logger.info(
                'TikTok follow click diagnostic: target=%s hit=%s inside_target=%s path=%s',
                diagnostic.get('target'), diagnostic.get('hit'),
                diagnostic.get('hit_inside_target'), diagnostic.get('path'),
            )
        self.pending['clicks'].add(identifier)
        token, generation = self.pending['token'], self.generation
        def valid():
            return (self.alive and self.active and generation == self.generation and
                    self.pending is not None and self.pending['token'] == token)
        def done(ok, error):
            if valid():
                response = json.dumps({'ok':ok, 'error':error}, ensure_ascii=True)
                self.view.RunScriptAsync(f'window.__accessibleClickDone?.({identifier}, {response});')
        if message_type == 'click':
            webview_native.click(self.view, value.get('x'), value.get('y'), done, valid)
        else:
            webview_native.key_press(self.view, value.get('key'), done, valid)

    def _type_text(self, value):
        """Type the approved comment text, at most once per command."""
        identifier, text = value.get('id'), value.get('text')
        if type(identifier) is not int:
            return

        token, generation = self.pending['token'], self.generation
        def valid():
            return (self.alive and self.active and generation == self.generation and
                    self.pending is not None and self.pending['token'] == token)
        def typed(ok, error):
            if valid():
                response = json.dumps({'ok':ok, 'error':error}, ensure_ascii=True)
                self.view.RunScriptAsync(f'window.__accessibleClickDone?.({identifier}, {response});')
        approved = self.pending.get('approved_text')
        if self.pending.get('typed'):
            logger.warning('Refused repeated page text input: platform=%s', self.platform)
            typed(False, 'O comentário já foi digitado uma vez. Nada mais foi digitado.')
            return

        if (approved is None or not isinstance(text, str) or text != approved or not text
                or len(text) > MAX_COMMENT_LENGTH):
            logger.warning('Refused page text input: platform=%s action=%s', self.platform, self.pending['action'])
            typed(False, 'A página pediu para digitar um texto diferente do confirmado. Nada foi digitado.')
            return

        self.pending['typed'] = True
        webview_native.insert_text(self.view, text, typed, valid)

    def close(self):
        self.alive = False
        self.ready = False
        self._stop_abort_watch()
        self.after_load = None
        self._after_load_expected_url = None
        self._after_load_unexpected = None
        if self.pending:
            self.pending['timer'].Stop()
            self.pending = None
