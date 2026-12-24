"""Player screen: every control is one more path to an action a shortcut already runs."""
from __future__ import annotations

import ctypes
import re
import unicodedata
from ctypes import wintypes

import wx

from app_logging import get_logger
from ui.shortcuts import SEEK_SECONDS, display_shortcut
from ui.sounds import popup_menu_sound, stop_menu_back_sound
from ui.webview_client import is_tiktok_live_url
from video_download import save_download_settings

logger = get_logger()

LOADING_TEXT = 'Carregando vídeo...'
# Actions a platform's site has no function for; the menu leaves them out there,
# and the shortcut keeps explaining why.
# Following is in the menu only on TikTok, where the profile confirms the change. On
# Instagram and YouTube undoing it was never checked against the site, and Kwai has none.
PLAYER_UNSUPPORTED = {'Kwai': frozenset({'toggle_like', 'toggle_favorite', 'not_interested', 'toggle_follow'}),
                      'Instagram': frozenset({'toggle_follow'}), 'YouTube': frozenset({'toggle_follow'})}
# What the page confirmed about the video on screen. It stops being true as soon
# as another video takes its place; the volume belongs to the player and stays.
VIDEO_STATE_KEYS = ('paused', 'liked', 'favorited', 'following', 'follow_button', 'position', 'duration')
# States the page can tell without a command, for the names of the buttons and of the menu.
READ_STATE_KEYS = ('liked', 'favorited', 'paused', 'following', 'follow_button')
TOGGLE_LABELS = {
    'paused': {None: 'Pausar ou reproduzir', True: 'Reproduzir', False: 'Pausar'},
    'liked': {None: 'Curtir ou descurtir', True: 'Descurtir', False: 'Curtir'},
    'favorited': {None: 'Salvar ou remover dos salvos', True: 'Remover dos salvos', False: 'Salvar'},
    'following': {None: 'Seguir ou deixar de seguir', True: 'Deixar de seguir', False: 'Seguir'},
}
# The Ações menu, top to bottom. A toggle names the state its label follows.
ACTION_MENU = (
    ('toggle_like', 'liked'),
    ('open_comments', 'Comentários'),
    ('download_video', 'Baixar vídeo'),
    ('download_audio', 'Baixar áudio'),
    ('toggle_favorite', 'favorited'),
    ('copy_link', 'Compartilhar'),
    ('toggle_follow', 'following'),
    ('read_follow_status', 'Verificar se você segue'),
    ('not_interested', 'Não tenho interesse'),
    ('toggle_mute', 'Ativar ou desativar mudo'),
    ('toggle_auto_scroll', 'Ativar ou desativar rolagem automática'),
)
# Offered only while a live stream is on screen: a common video has no chat.
LIVE_CHAT_ITEMS = (
    ('toggle_live_chat', 'Ativar ou desativar leitura do chat da live'),
    ('read_live_chat', 'Ler mensagens recentes do chat da live'),
)
SLIDER_KEYS = {
    'volume': {wx.WXK_RIGHT: 'volume_up', wx.WXK_LEFT: 'volume_down'},
    'progress': {wx.WXK_RIGHT: 'seek_forward_15', wx.WXK_LEFT: 'seek_back_15'},
}
# Keys a native slider would act on by itself. The value only changes through
# the existing actions, so these are swallowed instead of moving the thumb.
# The tabs at the top of the Player: what the platform is showing. The kinds are
# the ones open_library knows; None is the feed.
PLAYER_TABS = (('Feed inicial', None), ('Vídeos curtidos', 'liked'), ('Vídeos favoritos', 'favorites'))
# A tab opens once the person stays on it this long: the screen reader has said its
# name, and a tab only passed through on the way to another loads nothing.
TAB_SETTLE_MS = 500
PLAYER_TAB_SUPPORT = {'TikTok': frozenset({'liked', 'favorites'}), 'YouTube': frozenset({'liked'})}
PLAYER_TAB_NAMES = {'TikTok': 'TikTok', 'Instagram': 'Instagram', 'YouTube': 'YouTube Shorts', 'Kwai': 'Kwai'}


def tab_refusal(platform, kind):
    """Why a tab cannot be opened on this platform, or None when it can."""
    if kind is None or kind in PLAYER_TAB_SUPPORT.get(platform, ()):
        return None
    label = next(label for label, key in PLAYER_TABS if key == kind).lower()
    return f'O {PLAYER_TAB_NAMES.get(platform, platform)} não tem a lista de {label}.'


# The two actions each slider runs, lower first, for the shortcuts in its name.
SLIDER_ACTIONS = {'volume': ('volume_down', 'volume_up'), 'progress': ('seek_back_15', 'seek_forward_15')}
SLIDER_IGNORED_KEYS = frozenset({wx.WXK_HOME, wx.WXK_END, wx.WXK_PAGEUP, wx.WXK_PAGEDOWN})
MAX_DESCRIPTION_LINES = 6
WM_KEYDOWN, VK_DOWN = 0x0100, 0x28
VK_MENU = 0x12
# How often a menu Alt closed checks for Alt+Tab's switch, how long after Alt
# is released it still waits for it, and when a returning window reopens it.
ALT_POLL_MS, ALT_SWITCH_GRACE_MS, MENU_RETURN_MS = 100, 400, 150


def alt_held():
    if wx.Platform != '__WXMSW__':
        return False
    return bool(ctypes.windll.user32.GetAsyncKeyState(VK_MENU) & 0x8000)


def toggle_label(kind, state):
    """Button name for a state the page confirmed, or a neutral one while unknown."""
    return TOGGLE_LABELS[kind][state if isinstance(state, bool) else None]


def action_menu_items(platform, data, live=False):
    """(action, label) pairs the Ações menu offers for the video on screen.

    In a live stream the chat comes first, so the menu opens on it.
    """
    unsupported = set(PLAYER_UNSUPPORTED.get(platform, ()))
    if data.get('follow_button') is False:
        # The page has no button to click: already followed, or the user's own video.
        unsupported.add('toggle_follow')
    chat = list(LIVE_CHAT_ITEMS) if live else []
    return chat + [(action, toggle_label(label, data.get(label)) if label in TOGGLE_LABELS else label)
            for action, label in ACTION_MENU if action not in unsupported]


def label_with_shortcut(label, action, shortcuts):
    """A button's name followed by the key that runs the same action, as in 'Pausar Alt+P'."""
    key = (shortcuts or {}).get(action)
    return f'{label} {display_shortcut(key)}' if key else label


def slider_name(name, kind, shortcuts):
    """A slider's name followed by the two keys that move it."""
    keys = [display_shortcut(shortcuts[action]) for action in SLIDER_ACTIONS[kind]
            if (shortcuts or {}).get(action)]
    return f"{name} {' e '.join(keys)}" if keys else name


def wrapped_lines(text_width, width):
    """Lines a text of that width takes in a box, with room for breaks at spaces.

    Measured from the whole text instead of wrapping it: wx's own wordwrap
    indexes past the end of a text with emoji, and the Player would crash on a
    description like most of the ones TikTok has.
    """
    if width <= 0 or text_width <= 0:
        return 1
    return min(-(-int(text_width * 1.15) // int(width)), MAX_DESCRIPTION_LINES)


# Joiners keep emoji sequences such as families and flags whole.
KEPT_FORMAT_CHARACTERS = {'\u200c', '\u200d'}


def one_line(text, fallback):
    """The text on one line, without the characters nothing can read.

    Networks pad some names with unassigned or invisible characters (TikTok's feed
    showed an author as '@' and a row of U+FFF4), and the screen reader then read the
    field as blank. A text left with only punctuation tells nothing and uses the fallback.
    """
    readable = ''.join(character for character in str(text or '')
                       if unicodedata.category(character) not in ('Cn', 'Co', 'Cs', 'Cc', 'Cf')
                       or character in KEPT_FORMAT_CHARACTERS or character.isspace())
    readable = ' '.join(readable.split())
    if not any(unicodedata.category(character)[0] in 'LNS' for character in readable):
        return fallback
    return readable


def description_text(description):
    return one_line(description, 'Sem descrição disponível.')


def author_text(author):
    return one_line(author, 'Não identificado')


def duration_text(seconds):
    seconds = max(0, round(seconds))
    minutes, rest = divmod(seconds, 60)
    parts = []
    if minutes:
        parts.append(f"{minutes} {'minuto' if minutes == 1 else 'minutos'}")
    if rest or not minutes:
        parts.append(f"{rest} {'segundo' if rest == 1 else 'segundos'}")
    return ' e '.join(parts)


def progress_text(position, duration):
    if not isinstance(position, (int, float)):
        # Empty until the page answers: a stale value would be read as current.
        return ''
    if not isinstance(duration, (int, float)) or duration <= 0:
        return duration_text(position)
    return f'{duration_text(position)} de {duration_text(duration)}'


def volume_text(volume):
    return f'{volume}%' if isinstance(volume, int) else ''


def apply_player_result(data, action, result):
    """Record what a page answer confirmed about the video and the player."""
    link = data.get('link')
    if action in ('next_video', 'previous_video') or link != data.get('player_link'):
        for key in VIDEO_STATE_KEYS:
            data.pop(key, None)
        data['player_link'] = link
    if 'author' in result or 'description' in result:
        data.pop('player_loading', None)
    if isinstance(result.get('paused'), bool):
        data['paused'] = result['paused']
    if action == 'toggle_like' and isinstance(result.get('state'), bool):
        data['liked'] = result['state']
    if action == 'position':
        for key in ('liked', 'favorited'):
            if isinstance(result.get(key), bool):
                data[key] = result[key]
    if action == 'toggle_favorite' and isinstance(result.get('state'), bool):
        data['favorited'] = result['state']
    if isinstance(result.get('volume'), (int, float)) and action in ('volume_up', 'volume_down', 'position'):
        data['volume'] = round(result['volume'] * 100)
    if isinstance(result.get('position'), (int, float)) and (action in SEEK_SECONDS or action == 'position'):
        data['position'] = result['position']
    if action == 'position':
        duration = result.get('duration')
        data['duration'] = duration if isinstance(duration, (int, float)) and duration > 0 else None


class SliderAccessible(wx.Accessible):
    """Name and value as words.

    A native slider reports its value as a percentage of the range, which says
    nothing useful about a position in a video.
    """

    def __init__(self, window, name):
        super().__init__(window)
        self.name = name
        self.value = ''

    def GetName(self, childId):
        # The thumb and the page areas keep their native names.
        return (wx.ACC_OK, self.name) if childId == 0 else (wx.ACC_NOT_IMPLEMENTED, None)

    def GetValue(self, childId):
        return (wx.ACC_OK, self.value) if childId == 0 else (wx.ACC_NOT_IMPLEMENTED, None)


class TextAccessible(wx.Accessible):
    """The name the screen reader reads for the description and the author.

    A native button tells the screen reader each time its text changes, and the
    reader then speaks the new text if the button has the focus: every next video
    would read its whole description. The name given here stays as it was while
    the button keeps the focus and takes the new text when the focus comes back,
    as the former link did. Alt+D still reads the description at any moment.
    """

    def __init__(self, window, title, hint):
        super().__init__(window)
        # What the button is comes before its text and what Enter does comes after
        # it, so the text is not held back by an instruction already known. Both in
        # the name, not in the description, which the screen reader may be set not
        # to read.
        self.title = title
        self.hint = hint
        self.name = window.GetLabelText()

    def GetName(self, childId):
        if childId != 0:
            return (wx.ACC_NOT_IMPLEMENTED, None)
        # The stop makes the voice pause before the instruction.
        stop = '' if self.name.endswith(('.', '!', '?', '…')) else '.'
        return (wx.ACC_OK, f'{self.title}: {self.name}{stop} {self.hint}')


class NameAccessible(wx.Accessible):
    """A name read from its source each time it is asked for.

    A plain panel has no name of its own for the screen reader; SetName alone
    may not reach it.
    """

    def __init__(self, window, name):
        super().__init__(window)
        self.read_name = name

    def GetName(self, childId):
        return (wx.ACC_OK, self.read_name()) if childId == 0 else (wx.ACC_NOT_IMPLEMENTED, None)


def turn_page(book, index, tabs):
    """Show another screen without taking the focus away from the tabs above it.

    wx focuses the page it shows. For someone moving along the tabs that would
    read the first control of each one and end the walk; a page that cannot
    take the focus while it is being shown leaves it where it is.
    """
    if tabs is None or not tabs.HasFocus() or book.GetSelection() == index:
        book.SetSelection(index)
        return
    page = book.GetPage(index)
    page.Disable()
    try:
        quiet = wx.LogNull()  # wx logs the focus it could not set
        book.SetSelection(index)
        del quiet
    finally:
        page.Enable()


class PlayerPanelMixin:
    def _build_player_tabs(self, parent):
        """The feed and the account's lists, above the screen that shows the chosen one.

        A native tab control, so the screen reader says "guia" and the arrows
        move sideways as in any other. Its pages are empty: the Player or the
        list below is the content. It stays out of those screens so that going
        from one to the other never takes the focus from the tabs.
        """
        self.player_tabs = wx.Notebook(parent)
        self.player_tabs.SetName('Guias')
        for label, _kind in PLAYER_TABS:
            self.player_tabs.AddPage(wx.Panel(self.player_tabs), label)
        self.player_tabs.SetMinSize((-1, self.player_tabs.GetCharHeight() * 2 + 4))
        self.player_tabs.Bind(wx.EVT_NOTEBOOK_PAGE_CHANGED, self._player_tab_changed)
        return self.player_tabs

    def _sync_player_tabs(self, event=None):
        """The tabs are there for the Player and for the lists, and for no other screen."""
        if event is not None:
            event.Skip()
        page = self.activities.GetSelection()
        shown = page == 0 or (page == 2 and getattr(self, '_list_kind', None) is not None)
        if self.player_tabs.IsShown() != shown:
            self.player_tabs.Show(shown)
            self.player_tabs.GetParent().Layout()

    def _build_player(self):
        page = wx.Panel(self.activities)
        sizer = wx.BoxSizer(wx.VERTICAL)
        self._player_actions = {}
        self._player_order = []
        # Each button's name without its shortcut, which is added when shown.
        self._player_names = {}

        def add(control, action, parent_sizer, flags=wx.EXPAND | wx.ALL):
            self._player_actions[control] = action
            self._player_order.append(control)
            control.Bind(wx.EVT_SET_FOCUS, self._player_focused)
            parent_sizer.Add(control, 0, flags, 4)
            return control

        def button(parent, label, action, parent_sizer):
            control = wx.Button(parent, label=label)
            self._player_names[control] = label
            control.Bind(wx.EVT_BUTTON, lambda event, c=control: self._player_invoke(c))
            return add(control, action, parent_sizer)

        def text_button(parent, action, parent_sizer, title, hint):
            # The description and the author, as plain buttons named by their text.
            # A native link read some of them as blank and was announced as a link;
            # a button keeps the click (comments, the author's profile) and reads its text.
            control = wx.Button(parent, label=LOADING_TEXT, style=wx.BU_LEFT)
            if wx.Platform == '__WXMSW__':
                # BS_MULTILINE: a long description wraps instead of being cut.
                handle = control.GetHandle()
                user32 = ctypes.windll.user32
                user32.SetWindowLongW(handle, -16, user32.GetWindowLongW(handle, -16) | 0x2000)
            control.Bind(wx.EVT_BUTTON, lambda event, c=control: self._player_invoke(c))
            control.accessible = TextAccessible(control, title, hint)
            control.SetAccessible(control.accessible)
            # Bound after add(): wx runs the last binding first, so the name is the
            # current text before anything else handles the focus.
            add(control, action, parent_sizer)
            control.Bind(wx.EVT_SET_FOCUS, self._text_button_focused)
            return control

        def slider(parent, name, kind, parent_sizer):
            parent_sizer.Add(wx.StaticText(parent, label=name), 0, wx.LEFT | wx.TOP, 4)
            control = wx.Slider(parent, value=0, minValue=0, maxValue=100)
            control.kind = kind
            control.base_name = name
            control.accessible = SliderAccessible(control, name)
            control.SetAccessible(control.accessible)
            control.Bind(wx.EVT_KILL_FOCUS, self._player_slider_blur)
            # The mouse cannot seek or set the volume yet; undo what it dragged.
            control.Bind(wx.EVT_SLIDER, self._player_slider_dragged)
            return add(control, kind, parent_sizer)

        # Outside this page, but the first stop of the Player all the same.
        self._player_actions[self.player_tabs] = 'tabs'
        self._player_order.append(self.player_tabs)
        self.player_tabs.Bind(wx.EVT_SET_FOCUS, self._player_focused)

        self.back_button = button(page, 'Voltar', 'back_to_start_menu', sizer)
        self.search_button = button(page, 'Pesquisar', 'search', sizer)
        self.hide_interface_button = button(page, 'Ocultar interface', 'toggle_interface', sizer)

        # Plain sizers, not named group boxes: the screen reader would say
        # "Vídeo" or "Reprodução" on every move between the two groups, and
        # each control's own name already tells what it does.
        video = wx.BoxSizer(wx.VERTICAL)
        self.description_link = text_button(page, 'open_comments', video, 'Descrição', 'Enter abre os comentários')
        self.author_link = text_button(page, 'open_profile', video, 'Autor', 'Enter abre os vídeos do perfil')
        sizer.Add(video, 0, wx.EXPAND | wx.ALL, 4)
        self.player_focus_target = self.description_link

        playback = wx.BoxSizer(wx.VERTICAL)
        self.previous_button = button(page, 'Vídeo anterior', 'previous_video', playback)
        self.play_button = button(page, toggle_label('paused', None), 'toggle_playback', playback)
        self.next_button = button(page, 'Próximo vídeo', 'next_video', playback)
        self.volume_slider = slider(page, 'Volume', 'volume', playback)
        self.progress_slider = slider(page, 'Progresso', 'progress', playback)
        sizer.Add(playback, 0, wx.EXPAND | wx.ALL, 4)

        self.actions_button = button(page, 'Ações', 'actions_menu', sizer)

        sizer.AddStretchSpacer()
        page.SetSizer(sizer)
        self.player_page = page
        self.activities.AddPage(page, 'Player')

    def _player_controls(self):
        """Controls that can take the focus now, top to bottom."""
        if self.activities.GetSelection() == 2:
            # On the tabs of a list: what comes below them is the list.
            return self._search_controls()
        return [control for control in self._player_order if control.IsShown() and control.IsEnabled()]

    def _player_invoke(self, control):
        action = self._player_actions[control]
        if action == 'back_to_start_menu':
            self.back_to_start_menu()
        elif action == 'actions_menu':
            self._open_actions_menu()
        elif action == 'tabs':
            self._enter_player_tab()
        elif action == 'search':
            self._invoke_shortcut(action)
            # The shortcut stays silent as it always was; the button says what to do next.
            self.status('Pesquise aqui: digite o que procura e pressione Enter.')
        else:
            self._invoke_shortcut(action)

    def _live_on_screen(self):
        # Asked of the page address each time, so no stale answer outlives a live.
        client = self.clients.get('TikTok')
        return (self._active_name == 'TikTok' and client is not None and bool(client.active)
                and is_tiktok_live_url(client.view.GetCurrentURL()))

    def _live_chat_hint(self):
        """Where the chat is, once per live; empty for a common video."""
        data = self.platform_data.get('TikTok', {})
        if not self._live_on_screen():
            if self._active_name == 'TikTok':
                data.pop('live_guided', None)
            return ''
        address = self.clients['TikTok'].view.GetCurrentURL().split('?')[0]
        if data.get('live_guided') == address:
            return ''
        data['live_guided'] = address
        return 'Você está em uma live. As funções do chat estão no menu Ações.'

    def _set_up_live_menu(self, menu, items):
        """Keep the chat items out of the menu bar until a live is on screen."""
        self._live_menu, self._live_menu_items = menu, items
        self._live_menu_shown = True
        self._sync_live_menu()

    def _sync_live_menu(self, event=None):
        if event is not None:
            event.Skip()
            if event.GetMenu() != self._live_menu:
                return
        live = self._live_on_screen()
        if live == self._live_menu_shown:
            return
        self._live_menu_shown = live
        for index, item in enumerate(self._live_menu_items):
            if live:
                self._live_menu.Insert(index, item)
            else:
                self._live_menu.Remove(item)

    def _open_actions_menu(self):
        """Offer the video's actions in a native menu and run the chosen one.

        Windows handles the arrows, Enter and Esc, and the focus never leaves
        the button, so closing the menu lands back on it.
        """
        name = self._active_name
        menu = wx.Menu()
        actions = {}
        for action, label in action_menu_items(name, self.platform_data.get(name, {}), self._live_on_screen()):
            key = self.shortcuts.get(action, '')
            item = menu.Append(wx.ID_ANY, label + (f'\t{display_shortcut(key)}' if key else ''))
            actions[item.GetId()] = action
        if wx.Platform == '__WXMSW__':
            # A popup menu opens with nothing selected, and the screen reader
            # would only say "menu". The menu takes this Down as its first key.
            ctypes.windll.user32.PostMessageW(wintypes.HWND(self.GetHandle()), WM_KEYDOWN, VK_DOWN, 0)
        position = self.ScreenToClient(self.actions_button.ClientToScreen((0, self.actions_button.GetSize().height)))
        # Run the action only after the menu is gone: it may move the focus.
        self._actions_menu_left = self._actions_menu_away = False
        self._actions_menu_open = True
        try:
            chosen = self.GetPopupMenuSelectionFromUser(menu, position)
        finally:
            self._actions_menu_open = False
        menu.Destroy()
        if chosen not in actions and (self._actions_menu_away or not self._window_in_front() or alt_held()):
            # Windows closes a popup menu as soon as Alt goes down, before
            # Alt+Tab even switches windows, and again when another window
            # comes to the front. Only Esc or an action ends the menu: it comes
            # back, untouched, when this window does.
            self._actions_menu_left = True
            # Not a close: the back sound is only for Esc.
            stop_menu_back_sound(self)
            logger.info('Actions menu closed by a window switch; it reopens on return')
            if not self._actions_menu_away:
                wx.CallLater(ALT_POLL_MS, self._wait_for_alt_release, ALT_SWITCH_GRACE_MS)
            return
        popup_menu_sound(self, chosen in actions)
        if chosen in actions:
            self._invoke_shortcut(actions[chosen])

    def _window_in_front(self):
        if wx.Platform != '__WXMSW__':
            return True
        return ctypes.windll.user32.GetForegroundWindow() == self.GetHandle()

    def _wait_for_alt_release(self, grace):
        """Alt closed the menu: keep it for the window's return, unless no switch follows."""
        if not getattr(self, '_actions_menu_left', False) or getattr(self, '_actions_menu_away', False):
            return
        if alt_held():
            wx.CallLater(ALT_POLL_MS, self._wait_for_alt_release, ALT_SWITCH_GRACE_MS)
        elif grace > 0:
            # Windows switches only after Alt is released: give it a moment.
            wx.CallLater(ALT_POLL_MS, self._wait_for_alt_release, grace - ALT_POLL_MS)
        else:
            # Alt alone or an Alt shortcut, with no window switch: as before,
            # the menu stays closed.
            self._actions_menu_left = False

    def _actions_menu_activation(self, active):
        """Called by the window's activation: remembers or brings back a menu Alt+Tab closed."""
        if not active:
            if getattr(self, '_actions_menu_open', False) or getattr(self, '_actions_menu_left', False):
                self._actions_menu_away = True
                self._actions_menu_left = True
        elif getattr(self, '_actions_menu_left', False) and not getattr(self, '_actions_menu_open', False):
            self._actions_menu_away = False
            # After the activation: Windows gives the focus back to the button first.
            wx.CallLater(MENU_RETURN_MS, self._reopen_actions_menu)

    def _reopen_actions_menu(self):
        if not getattr(self, '_actions_menu_left', False) or getattr(self, '_closing_app', False):
            return
        self._actions_menu_left = False
        button = getattr(self, 'actions_button', None)
        focus = wx.Window.FindFocus()
        # Only where it was left: anything the user did since wins over the menu.
        if button and self.IsActive() and button.IsShownOnScreen() and focus in (button, None):
            if focus is None:
                button.SetFocus()
            self._open_actions_menu()

    def _player_key(self, event, focused):
        """Arrow, Tab and Enter handling for the Player. True when the key was used."""
        page = self.activities.GetSelection()
        if focused not in self._player_actions or not (page == 0 or page == 2 and focused is self.player_tabs):
            return False
        key = event.GetKeyCode()
        if key == wx.WXK_TAB and not event.ControlDown() and not event.AltDown():
            # Tab stays in the app, as on the other screens; F6 goes to the page.
            self._player_move(focused, -1 if event.ShiftDown() else 1, wrap=True)
            return True
        if event.HasAnyModifiers():
            return False
        if key in (wx.WXK_UP, wx.WXK_DOWN):
            self._player_move(focused, -1 if key == wx.WXK_UP else 1, wrap=False)
            return True
        kind = self._player_actions[focused]
        if kind in SLIDER_KEYS:
            if key in SLIDER_KEYS[kind]:
                self._invoke_shortcut(SLIDER_KEYS[kind][key])
                return True
            return key in SLIDER_IGNORED_KEYS
        if key in (wx.WXK_LEFT, wx.WXK_RIGHT):
            if focused is self.player_tabs:
                # The native control moves sideways by itself, and the screen
                # reader follows it. A tab the platform lacks is refused here,
                # before it is shown selected.
                target = self.player_tabs.GetSelection() + (1 if key == wx.WXK_RIGHT else -1)
                refusal = (tab_refusal(self._active_name, PLAYER_TABS[target][1])
                           if 0 <= target < len(PLAYER_TABS) else None)
                if refusal:
                    self.status(refusal)
                return bool(refusal)
            # Native navigation would move the focus sideways; only Up and Down do.
            return True
        if key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER):
            self._player_invoke(focused)
            return True
        return False

    def _player_move(self, source, offset, wrap):
        controls = self._player_controls()
        if source not in controls:
            return
        index = controls.index(source) + offset
        if wrap:
            index %= len(controls)
        if 0 <= index < len(controls):
            controls[index].SetFocus()

    def _render_player(self):
        """Show what is known about the active platform's video; says nothing."""
        name = self._active_name
        data = self.platform_data.get(name, {}) if name else {}
        loading = self.current() is not None and bool(data.get('player_loading'))
        self._set_player_text(self.description_link,
                              LOADING_TEXT if loading else description_text(data.get('description')))
        self._set_player_text(self.author_link, author_text(data.get('author')))
        self._player_names[self.play_button] = toggle_label('paused', data.get('paused'))
        # Every button, each time: a shortcut changed in the settings shows up here.
        tab = next((index for index, (_label, kind) in enumerate(PLAYER_TABS)
                    if kind is not None and kind == data.get('player_tab')), 0)
        if self.player_tabs.GetSelection() != tab:
            # ChangeSelection sends no event: this only shows what is already open.
            self.player_tabs.ChangeSelection(tab)
        shortcuts = getattr(self, 'shortcuts', None)
        for control, label in self._player_names.items():
            self._set_player_label(control, label_with_shortcut(label, self._player_actions[control], shortcuts))
        for slider in (self.volume_slider, self.progress_slider):
            slider.accessible.name = slider_name(slider.base_name, slider.kind, shortcuts)
        volume = data.get('volume')
        self._set_player_slider(self.volume_slider, volume if isinstance(volume, int) else 0, 100,
                                volume_text(volume))
        position, duration = data.get('position'), data.get('duration')
        known = isinstance(position, (int, float))
        length = round(duration) if isinstance(duration, (int, float)) and duration > 0 else 0
        self._set_player_slider(self.progress_slider, round(position) if known else 0,
                                max(length, round(position) if known else 0, 1),
                                progress_text(position, duration))

    def _set_player_label(self, control, label):
        # Rewriting an unchanged name would make the screen reader read it again.
        if control.GetLabel() != label:
            control.SetLabel(label)

    def _set_player_text(self, control, text):
        # SetLabelText, not SetLabel: an '&' in a description is text, not an access key.
        if control.GetLabelText() == text:
            return
        control.SetLabelText(text)
        accessible = getattr(control, 'accessible', None)
        if isinstance(accessible, TextAccessible) and (
                wx.Window.FindFocus() is not control or accessible.name == LOADING_TEXT):
            # With the focus on it, the name waits: a new video is not read by itself.
            # "Carregando vídeo..." is the exception: the person landed here waiting
            # for this text, and keeping it would claim a load that already ended.
            accessible.name = text
        # The button wraps its text only inside the height it is given.
        width = max(control.GetParent().GetClientSize().width - 24, 200)
        dc = wx.ClientDC(control)
        dc.SetFont(control.GetFont())
        lines = wrapped_lines(dc.GetTextExtent(text)[0], width)
        control.SetMinSize((-1, lines * (dc.GetCharHeight() + 2) + 10))
        self.player_page.Layout()

    def _set_player_slider(self, slider, value, maximum, text):
        focused = wx.Window.FindFocus() is slider
        text_changed = slider.accessible.value != text
        slider.accessible.value = text
        # Moving the thumb makes the screen reader speak the value. While the
        # slider has the focus the app has already announced the result, so the
        # thumb waits for the focus to leave instead of saying it twice.
        if focused and not getattr(self, '_player_reading', False):
            return
        if slider.GetMax() != maximum:
            slider.SetRange(0, maximum)
        if slider.GetValue() != value:
            slider.SetValue(value)
        elif focused and text_changed:
            # Same thumb position, new words (the duration just became known).
            wx.Accessible.NotifyEvent(wx.ACC_EVENT_OBJECT_VALUECHANGE, slider, wx.OBJID_CLIENT, 0)

    def _player_slider_dragged(self, event):
        self._player_reading = True
        try:
            self._render_player()
        finally:
            self._player_reading = False

    def _player_focused(self, event):
        event.Skip()
        control = event.GetEventObject()
        # Coming back from the comments or from the page returns here, not to the top.
        self.player_focus_target = control
        if isinstance(control, wx.Slider):
            self._read_player_position()
        elif control in (self.actions_button, self.play_button):
            self._read_player_states(control)

    def _text_button_focused(self, event):
        event.Skip()
        # Reached again: it reads the text it shows now.
        control = event.GetEventObject()
        control.accessible.name = control.GetLabelText()

    def _player_slider_blur(self, event):
        event.Skip()
        if event.GetEventObject() is self.progress_slider:
            # The video goes on playing: the next focus must not read this one.
            self.platform_data.get(self._active_name, {}).pop('position', None)
        wx.CallAfter(self._render_player_if_alive)

    def _render_player_if_alive(self):
        if not getattr(self, '_closing_app', False) and self:
            self._render_player()

    def _read_player_position(self):
        """Ask the page where the video is when a slider takes the focus."""
        name = self._active_name
        client = self.clients.get(name)
        if client is not None:
            # Outside the command queue, so a shortcut pressed now is not held back.
            client.read_position(lambda result, name=name: self._player_position_read(name, result))

    def _player_position_read(self, name, result):
        if self._closing_app or name not in self.platform_data:
            return
        if not isinstance(result, dict):
            # Silent: nothing was asked for, so there is no failure to announce.
            logger.info('Player position not available: platform=%s', name)
            return
        apply_player_result(self.platform_data[name], 'position', result)
        if name == self._active_name:
            # Nothing announces this read, so the slider itself speaks the value.
            self._player_reading = True
            try:
                self._render_player()
            finally:
                self._player_reading = False

    def _read_player_states(self, control=None, name=None):
        """Ask the page what the controls with a state should say.

        Liked, saved and paused come in one read, so the play button and the
        Ações menu say what they will do without waiting for a first click.
        """
        name = name or self._active_name
        data = self.platform_data.get(name)
        client = self.clients.get(name)
        if client is None or not isinstance(data, dict):
            return
        # A like or a save only changes through the app, so known ones are kept.
        # Playback also changes by itself (the video ends, the page pauses it).
        if control is not None and control is getattr(self, 'actions_button', None):
            # Following is left out: with only the icon on the avatar, asking again tells nothing.
            wanted = [label for action, label in ACTION_MENU if label in TOGGLE_LABELS
                      and label != 'following' and action not in PLAYER_UNSUPPORTED.get(name, ())]
            if all(isinstance(data.get(key), bool) for key in wanted):
                return
        # Outside the command queue, like the position: it must not hold a shortcut back.
        client.read_position(lambda result, name=name, link=data.get('link'):
                             self._player_states_read(name, result, link))

    def _player_states_read(self, name, result, link=None):
        if self._closing_app or name not in self.platform_data or not isinstance(result, dict):
            return
        data = self.platform_data[name]
        if link != data.get('link'):
            return  # Read for the video before: it says nothing about this one.
        before = tuple(data.get(key) for key in READ_STATE_KEYS)
        for key in READ_STATE_KEYS:
            if isinstance(result.get(key), bool):
                data[key] = result[key]
        if name == self._active_name and before != tuple(data.get(key) for key in READ_STATE_KEYS):
            self._render_player()

    def _build_hidden_page(self):
        """An empty page: nothing to walk through, only the shortcuts."""
        page = wx.Panel(self.activities, style=wx.WANTS_CHARS)
        page.SetName('Interface oculta')
        # Reached with nothing on it: its name says how to bring the controls back,
        # with the shortcut in use at that moment.
        page.accessible = NameAccessible(page, self._hidden_interface_hint)
        page.SetAccessible(page.accessible)
        self.activities.AddPage(page, 'Interface oculta')
        self.hidden_page_panel = page
        self.hidden_page = self.activities.GetPageCount() - 1
        self._interface_return_page = 0

    def _hidden_interface_hint(self):
        """How to get the controls back while the interface is hidden."""
        value = self.shortcuts.get('toggle_interface', '')
        way = display_shortcut(value) if value else 'O menu Player'
        return f'Interface oculta: {way} mostra os controles; F6 entra na página.'

    def _show_player_page(self):
        """Show the Player, or the empty page standing for it while the interface is hidden.

        False when hidden: the caller must leave the focus on the empty page.
        """
        if getattr(self, 'interface_hidden', False):
            self._interface_return_page, self._interface_return_focus = 0, None
            self.activities.SetSelection(self.hidden_page)
            self.hidden_page_panel.SetFocus()
            return False
        turn_page(self.activities, 0, getattr(self, 'player_tabs', None))
        return True

    def _keep_interface_hidden(self, hidden):
        """Remember the choice, so every video and the next start follow it."""
        self.interface_hidden = hidden
        try:
            save_download_settings({'interface_hidden': hidden})
        except OSError:
            logger.warning('Could not save the hidden interface setting', exc_info=True)

    def _apply_interface_setting(self):
        """After the settings are saved, the Player on screen follows the choice at once."""
        page = self.activities.GetSelection()
        if self.interface_hidden and page == 0:
            self._show_player_page()
        elif not self.interface_hidden and page == self.hidden_page:
            self.toggle_interface()

    def toggle_interface(self, event=None):
        """Hide every control of the panel, or bring back the page that was there.

        Hidden stays the choice until it is undone: a video opened later, from
        the feed or from a list, also plays behind the empty page.
        """
        key = display_shortcut(self.shortcuts.get('toggle_interface', ''))
        if self.activities.GetSelection() != self.hidden_page:
            self._interface_return_page = self.activities.GetSelection()
            self._interface_return_focus = wx.Window.FindFocus()
            self.activities.SetSelection(self.hidden_page)
            self.hidden_page_panel.SetFocus()
            self._keep_interface_hidden(True)
            self.status(f'Interface oculta. {key} mostra de novo.' if key else 'Interface oculta.')
            return
        self._keep_interface_hidden(False)
        page = self._interface_return_page
        self.activities.SetSelection(page)
        target = getattr(self, '_interface_return_focus', None)
        if page == 0 and target is self.hide_interface_button:
            target.SetFocus()
        elif page == 0:
            (self.player_focus_target or self.description_link).SetFocus()
        elif page == self.start_menu_page:
            self.start_menu.SetFocus()
        elif target and target.IsShownOnScreen() and target.IsEnabled():
            target.SetFocus()
        self.status('Interface visível.')

    def _player_tab_changed(self, event):
        event.Skip()
        refusal = tab_refusal(self._active_name, PLAYER_TABS[event.GetSelection()][1])
        if refusal:
            # Reached with the mouse: the keyboard is refused before the change.
            # The control cannot tell the new tab while it is still changing.
            self.player_tabs.ChangeSelection(max(event.GetOldSelection(), 0))
            self.status(refusal)
            return
        self._stop_tab_timer()
        # Also after the control finished changing: opening a tab redraws this one.
        self._tab_timer = wx.CallLater(TAB_SETTLE_MS, self._open_changed_tab, event.GetSelection())

    def _stop_tab_timer(self):
        timer, self._tab_timer = getattr(self, '_tab_timer', None), None
        if timer is not None:
            timer.Stop()
        return timer is not None

    def _open_changed_tab(self, index):
        """Open the tab the person stopped at; one only passed through is skipped."""
        self._tab_timer = None
        if not self._closing_app and self.player_tabs.GetSelection() == index:
            self._open_player_tab(index)

    def _open_player_tab(self, index):
        """Run the action that already exists for the tab: the feed or one of the lists."""
        kind = PLAYER_TABS[index][1]
        if kind is None:
            self.home(keep_focus=self.player_tabs.HasFocus())
        elif not self._reopen_library(kind):
            self.open_library(kind)

    def _enter_player_tab(self):
        """Enter on a tab goes into what it shows, as Down does; it never loads it again."""
        index = self.player_tabs.GetSelection()
        kind = PLAYER_TABS[index][1]
        page = self.activities.GetSelection()
        shown = page == 0 if kind is None else page == 2 and getattr(self, '_list_kind', None) == kind
        if self._stop_tab_timer() or not shown:
            self._open_player_tab(index)
        if kind is not None and self.activities.GetSelection() == 2:
            self.results_list.SetFocus()
        elif kind is None and self.activities.GetSelection() == 0:
            self._player_move(self.player_tabs, 1, wrap=False)

    def _reset_player_video(self, name):
        """Forget what was confirmed about a video that is being replaced."""
        data = self.platform_data.get(name)
        if not isinstance(data, dict):
            return
        for key in VIDEO_STATE_KEYS:
            data.pop(key, None)
        data['player_loading'] = True
        if name == self._active_name:
            self._render_player()

    def _player_load_failed(self, name):
        """Stop saying the video is loading once the page reported a failure."""
        data = self.platform_data.get(name)
        if isinstance(data, dict) and data.pop('player_loading', None) and name == self._active_name:
            self._render_player()

    def back_to_start_menu(self, event=None):
        """Close the platforms and show the start menu, where one is chosen again."""
        if not self._close_platforms():
            return
        # A tab passed through quickly would still open after the menu is shown.
        self._stop_tab_timer()
        self._show_start_menu()

    def _focus_player_top(self):
        """Coming from the start menu, the Player starts at the description.

        Set here and not when leaving the Player: hiding its page still sends a
        focus event to the control that was focused.
        """
        self.player_focus_target = self.description_link
        self.description_link.SetFocus()
