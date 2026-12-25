"""Silent, hidden profile page that lists liked or saved videos while the app is in use."""
import time

import wx
import wx.html2 as html2

from app_logging import get_logger
from ui.background_follow import SILENT_PAGE
from ui.webview_client import WebViewClient

TOTAL_TIMEOUT_MS = 300000
STEP_PAUSE_MS = 50
# Once the list is open, the rest is read slowly: scrolling hundreds of cards in a
# row loads their previews at a pace that TikTok answers by refusing video pages.
SLOW_STEP_PAUSE_MS = 3000
SETTLE_MS = 200
# How many times the site may replace the document before the first answer.
MAX_RESTARTS = 3

# Only these numbers from the page's step timing reach the log: never addresses or text.
TIMING_NUMBERS = ('open_ms', 'classify_ms', 'scroll_ms', 'cards', 'classified', 'queued')
VISIBILITY_STATES = ('visible', 'hidden', 'prerender')


def step_timing(result):
    """The page's timing of one listing step, reduced to safe numbers for the log."""
    timing = result.get('timing') if isinstance(result, dict) else None
    if not isinstance(timing, dict):
        return ''
    parts = []
    for key in TIMING_NUMBERS:
        value = timing.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            parts.append(f'{key}={int(value)}')
    if timing.get('visibility') in VISIBILITY_STATES:
        parts.append(f"visibility={timing['visibility']}")
    return ' '.join(parts)


class BackgroundLibrary:
    """Reads a profile tab in short steps and reports every growth of the list.

    It shares the player's WebView2 session through a separate hidden view, so
    the visible player can open videos while the rest of the list keeps loading.
    """

    action = 'library_step'
    exact_url = True

    def __init__(self, parent, kind, profile_url, on_update, on_error, platform='TikTok', fast_until=None):
        self.kind = kind
        # Steps run back to back until this many videos are read; None keeps them fast.
        self.fast_until = fast_until
        self.slowed = False
        self.platform = platform
        self.created = time.monotonic()
        self.profile_url = profile_url
        self.on_update = on_update
        self.on_error = on_error
        self.done = False
        # Still reading. A finished search keeps its page, so having a worker says nothing.
        self.busy = True
        self.started = False
        self.restarts = 0
        self.step_generation = None
        self.timer = None
        self.load_timer = None
        # Measurements of a slow listing: page loads seen, steps run, when the last step began.
        self.page_loads = 0
        self.steps = 0
        self.step_began = None
        self.host = wx.Panel(parent, size=(1000, 800))
        self.host.Hide()
        # A disabled host keeps the hidden browser from ever taking the keyboard focus:
        # WebView2 grabs it when created, and wx then hands it to the last visible
        # control of the window ("Voltar ao feed") instead of the list being filled.
        self.host.Disable()
        self.view = html2.WebView.New(backend=html2.WebViewBackendEdge)
        self.view.SetCanFocus(False)
        self.client = WebViewClient(
            self.view, platform, lambda: None, self.failed,
            prelude=SILENT_PAGE, before_load=lambda: self.view.SetCanFocus(False),
        )

    def start(self):
        self.client.target_url = self.profile_url
        self.client.after_load = self.loaded
        if self.exact_url:
            self.client._after_load_expected_url = self.profile_url
            self.client._after_load_unexpected = self.redirected
        self.timer = wx.CallLater(TOTAL_TIMEOUT_MS, self.failed, 'O carregamento demorou demais.')
        if not self.view.Create(self.host, size=(1000, 800)):
            self.failed('Não foi possível abrir a página do perfil.')
            return
        if not self.done:
            self.client.initialize()

    def _elapsed(self):
        return time.monotonic() - self.created

    def loaded(self):
        if self.done or self.started:
            return
        self.page_loads += 1
        get_logger().info('Library timing: platform=%s kind=%s page_load=%d at=%.1fs',
                          self.platform, self.kind, self.page_loads, self._elapsed())
        self._wait_for_settled_load()

    def _wait_for_settled_load(self):
        if self.done or self.started:
            return
        # TikTok may replace the first profile document with a second one at the
        # same URL. Start early anyway: a step cut short by it runs again.
        if self.load_timer:
            self.load_timer.Stop()
        generation = self.client.generation
        self.load_timer = wx.CallLater(SETTLE_MS, self._start_after_settled_load, generation)

    def _start_after_settled_load(self, generation):
        self.load_timer = None
        if self.done or self.started:
            return
        if self.client.generation != generation or not self.client.ready:
            self._wait_for_settled_load()
            return
        self.started = True
        get_logger().info('Library timing: platform=%s kind=%s reading_starts at=%.1fs',
                          self.platform, self.kind, self._elapsed())
        self.view.RunScriptAsync(SILENT_PAGE)
        self._step()

    def _step(self):
        if self.done:
            return
        self.step_generation = self.client.generation
        self.step_began = time.monotonic()
        self.client.execute(self.action, self._argument(), self._stepped)

    def _argument(self):
        return self.kind

    def _stepped(self, result):
        if self.done:
            return
        if result.get('ok') is not True:
            if self._restart_on_new_document():
                return
            self.failed(result.get('error') or 'A página não respondeu.')
            return
        self.restarts = MAX_RESTARTS
        finished = bool(result.get('done'))
        self.steps += 1
        took = time.monotonic() - self.step_began if self.step_began else 0.0
        get_logger().info('Library timing: platform=%s kind=%s step=%d took=%.1fs results=%d done=%s at=%.1fs %s',
                          self.platform, self.kind, self.steps, took, len(result.get('results') or []),
                          finished, self._elapsed(), step_timing(result))
        self.on_update(self, result.get('results') or [], finished)
        if finished:
            self._finished()
        else:
            wx.CallLater(self._pause(len(result.get('results') or [])), self._step)

    def _pause(self, read):
        """Fast until the first videos are ready, then gentle with the site."""
        if self.fast_until is None or read < self.fast_until:
            return STEP_PAUSE_MS
        if not self.slowed:
            self.slowed = True
            get_logger().info('Library timing: platform=%s kind=%s slowing_down results=%d at=%.1fs',
                              self.platform, self.kind, read, self._elapsed())
        return SLOW_STEP_PAUSE_MS

    def _restart_on_new_document(self):
        """Begin again when the site replaced the page before anything was listed."""
        if self.restarts >= MAX_RESTARTS or self.client.generation == self.step_generation:
            return False
        self.restarts += 1
        self.started = False
        self._wait_for_settled_load()
        return True

    def _finished(self):
        self.close()

    def redirected(self, url):
        self.failed('O TikTok redirecionou a página. Verifique o login (F6) e tente de novo.')

    def failed(self, message):
        if self.done:
            return
        get_logger().info('Library timing: platform=%s kind=%s failed steps=%d at=%.1fs',
                          self.platform, self.kind, self.steps, self._elapsed())
        self.close()
        self.on_error(self, message)

    def close(self):
        if self.done:
            return
        self.done = True
        self.busy = False
        if self.timer:
            self.timer.Stop()
        if self.load_timer:
            self.load_timer.Stop()
        self.client.close()
        # Destroying the document cancels any pending script.
        wx.CallAfter(self.host.Destroy)


class BackgroundSearch(BackgroundLibrary):
    """Reads a search in the same short steps, and waits for a request for more.

    A search has no end, so it stops at a limit. The page stays open there: more
    results go on from the last one instead of scrolling it all again.
    """

    action = 'search_step'
    # The site rewrites the address of a search; a login page is told by the script.
    exact_url = False

    def __init__(self, parent, url, limit, on_update, on_error, platform, shown=0):
        super().__init__(parent, 'search', url, on_update, on_error, platform)
        self.limit = limit
        # How many results the list already had when this batch was asked for.
        self.shown = shown
        self._resume = False

    def _argument(self):
        resume, self._resume = self._resume, False
        return {'limit': self.limit, 'resume': resume}

    def _stepped(self, result):
        if result.get('done'):
            self.busy = False
        super()._stepped(result)

    def _finished(self):
        if self.timer:
            self.timer.Stop()
            self.timer = None

    def more(self, limit, shown):
        self.limit, self.shown = limit, shown
        self.busy = self._resume = True
        self.timer = wx.CallLater(TOTAL_TIMEOUT_MS, self.failed, 'O carregamento demorou demais.')
        self._step()
