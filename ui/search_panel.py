"""Search screen: walked with the same keys as the Player, and told what happened."""
from __future__ import annotations

import time

import wx

from app_logging import get_logger
from instagram.search import normalize_reel_results
from kwai.search import normalize_kwai_results
from tiktok.search import normalize_search_results
from ui.sounds import play as play_sound
from youtube.search import normalize_youtube_results

logger = get_logger()

SEARCH_BATCH = 150  # results loaded by themselves, and again for each request for more
SEARCH_FIRST_BATCH = 20
SEARCH_FIRST_WAIT = 10  # seconds before the list opens with what has arrived
NORMALIZERS = {'TikTok': normalize_search_results, 'Instagram': normalize_reel_results,
               'YouTube': normalize_youtube_results, 'Kwai': normalize_kwai_results}


def merge_search_results(current, additional, limit=50):
    """Append unseen normalized results without changing the current order."""
    merged = {}
    for item in tuple(current or ()) + tuple(additional or ()):
        url = getattr(item, 'url', None)
        if url and len(merged) < limit:
            merged.setdefault(url, item)
    return tuple(merged.values())


def search_done_message(total, added=None):
    """What to say when the list opens; `added` is given after loading more."""
    if added is not None:
        if not added:
            return f'Nenhum resultado novo. A lista continua com {total}.'
        new = '1 resultado novo' if added == 1 else f'{added} resultados novos'
        return f'{new} no fim da lista. Total: {total}.'
    count = '1 resultado' if total == 1 else f'{total} resultados'
    return f'Pesquisa concluída. {count}. Use as setas para escolher e Enter para abrir.'


LIST_NAMES = {'liked': 'Vídeos curtidos', 'favorites': 'Vídeos favoritos'}
SEARCH_HINT = ('Seta para baixo entra nos resultados. Use as setas para escolher e Enter para abrir. '
               'No vídeo, Esc volta à lista; na lista, Esc volta ao feed.')
LIBRARY_HINT = 'Use as setas para escolher e Enter para abrir. No vídeo, Esc volta à lista; na lista, Esc volta ao feed.'


class SearchPanelMixin:
    def _name_results(self, kind=None):
        """The same list shows a search or the account's videos; its name says which."""
        name = LIST_NAMES.get(kind, 'Resultados da pesquisa')
        if self.results_list.GetName() != name:
            self.results_list.SetName(name)
        self._set_list_screen(kind)

    def _set_list_screen(self, kind=None):
        """Liked and saved videos get a screen of their own: a title, the list and the way back.

        Searching has nothing to do there, so the search field and its "load more"
        button leave the screen and the Tab order with it.
        """
        library = kind in LIST_NAMES
        heading = getattr(self, 'library_heading', None)
        if heading is None:
            return
        changed = heading.IsShown() != library
        if library and heading.GetLabel() != LIST_NAMES[kind]:
            heading.SetLabel(LIST_NAMES[kind])
            changed = True
        if not changed:
            return
        heading.Show(library)
        for control in (self.search_title, self.query_field, self.load_more_button):
            control.Show(not library)
        self.search_hint.SetLabel(LIBRARY_HINT if library else SEARCH_HINT)
        self.search_progress_label.SetLabel('Carregando a lista...' if library else 'Pesquisa em andamento...')
        self.search_progress_label.SetName('Carregando a lista' if library else 'Pesquisa em andamento')
        self.results_list.GetParent().Layout()

    def _showing_library(self):
        heading = getattr(self, 'library_heading', None)
        return heading is not None and heading.IsShown()

    def _focus_query(self):
        """The search field, brought back first if the screen was showing a library."""
        self._set_list_screen(None)
        self.query_field.SetFocus()

    def _await_library(self, name, kind):
        """Put the focus on the list that is about to be filled."""
        self.platform_data[name]['player_tab'] = kind
        self._name_results(kind)
        self.results_list.SetFocus()

    def _list_on_screen(self, name):
        return name == self._active_name and self.activities.GetSelection() == 2

    def _list_news(self, name, message):
        """Speak about a list only while it is on screen; elsewhere the status bar keeps it."""
        if self._list_on_screen(name):
            self.status(message)
        else:
            self.SetStatusText(message)

    def _give_up_unopened_list(self, name):
        """Leaving the list screen before the list opened gives it up, in silence."""
        if self._list_on_screen(name):
            return False
        self._cancel_library()
        self._set_search_loading(False)
        return True

    def _stop_unopened_library(self):
        """Leaving before the list opened gives it up, or it would take the screen later."""
        if not self.platform_data.get(self._active_name, {}).get('results'):
            self._cancel_library()
        self._set_search_loading(False)

    def _start_search_worker(self, name, url, limit=SEARCH_BATCH, shown=0):
        """Read the search on a hidden page. False when that page could not be opened."""
        from ui.background_library import BackgroundSearch
        self._cancel_library()
        try:
            worker = BackgroundSearch(
                self.panel, url, limit,
                lambda w, raw, done: self._search_update(w, name, raw, done),
                lambda w, message: self._search_error(w, name, message),
                platform=name, shown=shown)
            self._library_worker = worker
            worker.start()
        except Exception:
            logger.exception('Could not start the search worker')
            self._library_worker = None
            return False
        return True

    def _search_update(self, worker, name, raw, finished):
        data = self.platform_data.get(name)
        if worker is not self._library_worker or self._closing_app or data is None:
            return
        shown = data.get('results') or ()
        results = merge_search_results(shown, NORMALIZERS[name](raw, worker.limit), worker.limit)
        first = not shown
        if first and self._give_up_unopened_list(name):
            return
        if first and not finished and len(results) < SEARCH_FIRST_BATCH and not (
                results and time.monotonic() - worker.created >= SEARCH_FIRST_WAIT):
            self.SetStatusText(f'Pesquisando no {name}: {len(results)} resultados...')
            return
        if not results:
            self._search_found_nothing(name)
            return
        active = name == self._active_name
        if len(results) > len(shown):
            data['results'] = results
            if active:
                self._show_library_results(results, first)
                self.load_more_button.Enable()
        if first:
            data['result_index'] = 0
            self.results_list.SetFocus()
            play_sound('lista')
        if first or finished:
            self._set_search_loading(False)
        if finished:
            self._list_news(name, search_done_message(len(results), None if first else len(results) - worker.shown))
        elif first:
            self.status(f'{len(results)} primeiros resultados. O restante carrega sozinho. '
                        'Use as setas para escolher e Enter para abrir.')
        else:
            self.SetStatusText(f'Carregando resultados: {len(results)}...')

    def _search_error(self, worker, name, message):
        if worker is not self._library_worker or self._closing_app:
            return
        self._library_worker = None
        total = len(self.platform_data.get(name, {}).get('results') or ())
        logger.warning('Search worker stopped: platform=%s results=%s message=%s', name, total, message)
        if not total:
            if not self._give_up_unopened_list(name):
                self._search_found_nothing(name)
            return
        self._set_search_loading(False)
        self._list_news(name, f'Não foi possível carregar o restante da lista. {total} resultados disponíveis.')

    def _search_found_nothing(self, name):
        """Search on the visible page instead: there F6 reaches a login or a check."""
        if self._give_up_unopened_list(name):
            return
        self._cancel_library()
        self.status(f'Ainda sem resultados. Tentando pela página do {name}...')
        self._search_on_page(name, self.platform_data[name]['search_url'])

    def _search_on_page(self, name, url):
        client = self.clients[name]
        client.set_active(True)
        client.navigate(url, lambda: self.dispatch('collect_search_results') if name == self._active_name else None,
                        quiet=True)

    def load_more_results(self, event=None):
        """Add another batch to the end of the list, going on from the open page."""
        name = self._active_name
        data = self.platform_data.get(name, {})
        url = data.get('search_url')
        if not url or name not in self.clients:
            self.status('Faça uma pesquisa antes de carregar mais resultados.')
            return
        worker = getattr(self, '_library_worker', None)
        if worker is not None and worker.busy:
            self.status('A lista ainda está carregando.')
            return
        shown = len(data.get('results') or ())
        limit = shown + SEARCH_BATCH
        if worker is not None and worker.profile_url == url:
            worker.more(limit, shown)
        elif not self._start_search_worker(name, url, limit, shown):
            self.status('Não foi possível carregar mais resultados.')
            return
        self._set_search_loading(True)
        self.status('Carregando mais resultados...')

    def _search_controls(self):
        """Controls that can take the focus now, top to bottom."""
        return [control for control in (self.query_field, self.results_list, self.load_more_button, self.feed_button)
                if control.IsShown() and control.IsEnabled()]

    def _search_key(self, event, focused):
        """Arrows and Enter on the search screen. True when the key was used."""
        if self.activities.GetSelection() != 2 or event.HasAnyModifiers():
            return False
        key = event.GetKeyCode()
        button = {self.load_more_button: self.load_more_results, self.feed_button: self.home}.get(focused)
        if button and key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            button()
            return True
        if button and key in (wx.WXK_LEFT, wx.WXK_RIGHT):
            # As in the Player: only Up and Down walk the controls.
            return True
        if key not in (wx.WXK_UP, wx.WXK_DOWN):
            return False
        controls = self._search_controls()
        if focused not in controls:
            return False
        offset = -1 if key == wx.WXK_UP else 1
        if self._showing_library() and focused is self.results_list and not self.results_list.GetCount():
            # The liked or saved list is the whole screen: while it fills, the arrows stay on it.
            self.status('A lista ainda está carregando.')
            return True
        if focused is self.results_list:
            # The list keeps the arrows until its edge, and then lets them out.
            edge = 0 if offset < 0 else self.results_list.GetCount() - 1
            if self.results_list.GetCount() and self.results_list.GetSelection() != edge:
                return False
        index = controls.index(focused) + offset
        if 0 <= index < len(controls):
            if (controls[index] is self.results_list and not self.results_list.GetCount()
                    and not self._showing_library()):
                # An empty search list has nothing to read; go past it.
                index += offset
            controls[index].SetFocus()
        return True

    def _leave_hidden_list_video(self):
        """Esc behind the hidden interface: back to the list the video came from."""
        data = self.platform_data.get(self._active_name, {})
        if (self._interface_return_page == 0 and data.get('is_list_mode') is True
                and data.get('results')):
            self.return_to_results()

    def _leave_list_video(self, focused):
        """Esc on a video opened from a list goes back to the list. True when it did."""
        data = self.platform_data.get(self._active_name, {})
        if (self.activities.GetSelection() != 0 or focused is self.current()
                or data.get('is_list_mode') is not True or not data.get('results')):
            return False
        self.return_to_results()
        return True
