"""Silent, hidden profile page that lists liked or saved videos while the app is in use."""
import time

import wx
import wx.html2 as html2

from ui.background_follow import SILENT_PAGE
from ui.webview_client import WebViewClient

TOTAL_TIMEOUT_MS = 300000
STEP_PAUSE_MS = 50
SETTLE_MS = 200
# How many times the site may replace the document before the first answer.
MAX_RESTARTS = 3


class BackgroundLibrary:
    """Reads a profile tab in short steps and reports every growth of the list.

    It shares the player's WebView2 session through a separate hidden view, so
    the visible player can open videos while the rest of the list keeps loading.
    """

    action = 'library_step'
    exact_url = True

    def __init__(self, parent, kind, profile_url, on_update, on_error, platform='TikTok'):
        self.kind = kind
        self.platform = platform
        self.created = time.monotonic()
        self.profile_url = profile_url
        self.on_update = on_update
        self.on_error = on_error
        self.done = False
        self.started = False
        self.restarts = 0
        self.step_generation = None
        self.timer = None
        self.load_timer = None
        self.host = wx.Panel(parent, size=(1000, 800))
        self.host.Hide()
        self.view = html2.WebView.New(backend=html2.WebViewBackendEdge)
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

    def loaded(self):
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
            self.loaded()
            return
        self.started = True
        self.view.RunScriptAsync(SILENT_PAGE)
        self._step()

    def _step(self):
        if self.done:
            return
        self.step_generation = self.client.generation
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
        self.on_update(self, result.get('results') or [], finished)
        if finished:
            self._finished()
        else:
            wx.CallLater(STEP_PAUSE_MS, self._step)

    def _restart_on_new_document(self):
        """Begin again when the site replaced the page before anything was listed."""
        if self.restarts >= MAX_RESTARTS or self.client.generation == self.step_generation:
            return False
        self.restarts += 1
        self.started = False
        self.loaded()
        return True

    def _finished(self):
        self.close()

    def redirected(self, url):
        self.failed('O TikTok redirecionou a página. Verifique o login (F6) e tente de novo.')

    def failed(self, message):
        if self.done:
            return
        self.close()
        self.on_error(self, message)

    def close(self):
        if self.done:
            return
        self.done = True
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
        self.busy = True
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
