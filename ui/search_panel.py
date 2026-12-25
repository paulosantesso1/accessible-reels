"""Search screen: walked with the same keys as the Player, and told what happened."""
from __future__ import annotations

import time

import wx

from app_logging import get_logger
from instagram.search import normalize_reel_results
from kwai.search import normalize_kwai_results
from tiktok.search import normalize_search_results
from ui.player_panel import turn_page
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


def search_done_message(total, added=None, profile=False):
    """What to say when the list opens; `added` is given after loading more.

    A profile's videos are listed the same way, but nothing was searched for.
    """
    one, many = ('vídeo', 'vídeos') if profile else ('resultado', 'resultados')
    if added is not None:
        if not added:
            return f'Nenhum {one} novo. A lista continua com {total}.'
        new = f'1 {one} novo' if added == 1 else f'{added} {many} novos'
        return f'{new} no fim da lista. Total: {total}.'
    count = f'1 {one}' if total == 1 else f'{total} {many}'
    done = 'Vídeos do perfil carregados' if profile else 'Pesquisa concluída'
    return f'{done}. {count}. Use as setas para escolher e Enter para abrir.'


SEARCH_HELP = ('Seta para baixo entra nos resultados. Use as setas para escolher e Enter para abrir. '
               'No vídeo, Esc volta à lista; na lista, Esc volta ao feed.')
TAB_LIST_HELP = ('Seta para baixo entra na lista e seta para cima volta às guias. Enter abre o vídeo. '
                 'No vídeo, Esc volta à lista; na lista, Esc volta ao feed.')
LIST_NAMES = {'liked': 'Vídeos curtidos', 'favorites': 'Vídeos favoritos'}
# A profile's videos open on the search screen, read like a search.
PROFILE_LIST_NAME = 'Vídeos do perfil'


class SearchPanelMixin:
    def _name_results(self, kind=None):
        """The same list shows a search or the account's videos; its name says which."""
        name = PROFILE_LIST_NAME if kind == 'profile' else LIST_NAMES.get(kind, 'Resultados da pesquisa')
        if self.results_list.GetName() != name:
            self.results_list.SetName(name)
        # Liked, saved and a profile's videos are loaded, not searched for.
        loaded = kind in LIST_NAMES or kind == 'profile'
        progress = f'Carregando {name[0].lower()}{name[1:]}' if loaded else 'Pesquisa em andamento'
        self.search_progress_label.SetLabel(f'{progress}...')
        self.results_list.Show(kind not in LIST_NAMES or getattr(self, '_list_kind', None) is not None)
        self.search_progress_label.SetName(progress)
        self.search_progress.SetName(progress)

    def _show_list_screen(self, kind=None):
        """Show the search or, given a kind, only the list of that tab.

        Both use the same list, but a tab has nothing to search for: there the
        screen is the content of the tab, on the same level as the feed.
        """
        self._list_kind = kind
        self._list_platform = self._active_name if kind else None
        for control in (self.query_label, self.query_field, self.load_more_button, self.feed_button):
            control.Show(kind is None)
        # The videos of a tab are not results of a search that was never made.
        self.results_list.Show(bool(kind) or 'library' not in self.platform_data.get(self._active_name, {}))
        self.list_help.SetLabel(TAB_LIST_HELP if kind else SEARCH_HELP)
        self.list_help.Wrap(320)
        turn_page(self.activities, 2, self.player_tabs)
        self._sync_player_tabs()
        self.query_field.GetParent().Layout()

    def _focus_query(self):
        """The search field, on the search screen: a tab's list has no field."""
        self._show_list_screen()
        self.query_field.SetFocus()

    def _leave_other_platform_list(self):
        """A tab's list belongs to its platform: another one starts at its Player."""
        if (self.activities.GetSelection() != 2 or getattr(self, '_list_kind', None) is None
                or self._list_platform == self._active_name):
            return
        self._list_kind = self._list_platform = None
        if self._show_player_page():
            self._focus_player_top()

    def _enter_list(self):
        """Focus the list, unless the person is on the tabs. True when the list has it.

        Changing tabs with the arrows must not take the focus away from them.
        """
        if self.player_tabs.HasFocus():
            return False
        self.results_list.SetFocus()
        return True

    def _take_focus_for_list(self):
        """The list that just opened takes the focus only from where it was awaited.

        From the tabs it stays there; anywhere else the person went meanwhile,
        such as the page (F6), it stays too. Returns the hint to add to the news.
        """
        focused = wx.Window.FindFocus()
        if focused is self.player_tabs:
            return 'Seta para baixo entra na lista. '
        if focused is None or focused is self.results_list or focused is self.panel:
            self.results_list.SetFocus()
        return ''

    def _await_library(self, kind):
        """Name the list that is about to be filled and, if asked for directly, go to it."""
        self._name_results(kind)
        self._enter_list()

    def _list_on_screen(self, name):
        if name != self._active_name or self.activities.GetSelection() != 2:
            return False
        # A tab's list left for the search goes on loading, but out of sight.
        return getattr(self, '_list_kind', None) is not None or 'library' not in self.platform_data.get(name, {})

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
        profile = bool(data.get('profile_list'))
        many = 'vídeos' if profile else 'resultados'
        if first and not finished and len(results) < SEARCH_FIRST_BATCH and not (
                results and time.monotonic() - worker.created >= SEARCH_FIRST_WAIT):
            self.SetStatusText(f'Carregando o perfil no {name}: {len(results)} vídeos...' if profile
                               else f'Pesquisando no {name}: {len(results)} resultados...')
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
        hint = ''
        if first:
            data['result_index'] = 0
            if profile:
                # As a tab's list: the focus comes only from where the list was awaited.
                hint = self._take_focus_for_list()
            elif wx.Window.FindFocus() in (None, self.query_field, self.results_list, self.panel):
                # From the field where Enter was pressed; someone who went elsewhere
                # meanwhile, such as the page (F6), stays there.
                self.results_list.SetFocus()
            play_sound('lista')
        if first or finished:
            self._set_search_loading(False)
        if finished:
            self._list_news(name, hint + search_done_message(
                len(results), None if first else len(results) - worker.shown, profile=profile))
        elif first:
            self.status(f'{hint}{len(results)} primeiros {many}. O restante carrega sozinho. '
                        'Use as setas para escolher e Enter para abrir.')
        else:
            self.SetStatusText(f'Carregando {many}: {len(results)}...')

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
        many = 'vídeos' if self.platform_data.get(name, {}).get('profile_list') else 'resultados'
        self._list_news(name, f'Não foi possível carregar o restante da lista. {total} {many} disponíveis.')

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
        # A profile's grid needs more scrolling before it is read to its end.
        argument = 'profile' if self.platform_data.get(name, {}).get('profile_list') else None
        client.navigate(url, lambda: self.dispatch('collect_search_results', argument)
                        if name == self._active_name else None, quiet=True)

    def load_more_results(self, event=None):
        """Add another batch to the end of the list, going on from the open page."""
        name = self._active_name
        data = self.platform_data.get(name, {})
        url = data.get('search_url')
        if not url or name not in self.clients:
            self.status('Faça uma pesquisa antes de carregar mais resultados.')
            return
        worker = getattr(self, '_library_worker', None)
        # The worker may be reading another network's liked videos: a new batch replaces
        # that reading, as a new search does.
        if worker is not None and worker.busy and worker.profile_url == url:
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

    def _awaited_list(self):
        """A list asked for by itself (a tab's, or a profile's) and still empty while it loads.

        Unlike an empty search list, it is where the person is waiting: the arrows stay on it.
        """
        own = getattr(self, '_list_kind', None) or self.platform_data.get(self._active_name, {}).get('profile_list')
        return bool(own) and not self.results_list.GetCount() and getattr(self, '_search_loading', False) is True

    def _search_controls(self):
        """Controls that can take the focus now, top to bottom."""
        controls = (getattr(self, 'player_tabs', None), self.query_field, self.results_list,
                    self.load_more_button, self.feed_button)
        return [control for control in controls if control is not None and control.IsShown() and control.IsEnabled()]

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
        if offset > 0 and focused is self.results_list and self._awaited_list():
            # The list is what the person is waiting for: say why it is still empty
            # instead of moving on to the buttons below it.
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
                    and getattr(self, '_list_kind', None) is None and not self._awaited_list()):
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
