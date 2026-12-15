"""Start menu: a list of what can be done before any video is open."""
from __future__ import annotations

import wx

from ui.shortcuts import action_shortcut
from ui.sounds import play as play_sound

# (label, shortcut action, platform). Every item runs the action its shortcut
# already runs, so the menu can never behave differently from the keyboard.
# Platforms come first, in the order of Ctrl+1..Ctrl+4.
START_MENU_ITEMS = (
    ('TikTok', 'select_tiktok', 'TikTok'),
    ('Instagram', 'select_instagram', 'Instagram'),
    ('YouTube Shorts', 'select_youtube', 'YouTube'),
    ('Kwai', 'select_kwai', 'Kwai'),
    ('Abrir link', 'open_link', None),
    ('Configurações', 'open_settings', None),
    ('Ajuda de atalhos', 'show_help', None),
    ('Sair', 'exit', None),
)


def start_menu_hint(shortcuts=None):
    """Written hint; it names the keys in use, since both can be remapped."""
    return ('Use as setas para escolher e Enter para acionar. '
            f"{action_shortcut('show_help', shortcuts)} mostra os atalhos; "
            f"{action_shortcut('open_settings', shortcuts)} abre as Configurações.")


def start_menu_labels(opened_platforms):
    """Item names, telling only what the app knows: opened here or not, never logged in."""
    opened = set(opened_platforms)
    return [label if platform is None else f"{label}, {'aberto' if platform in opened else 'não aberto'}"
            for label, _action, platform in START_MENU_ITEMS]


class StartMenuMixin:
    def _build_start_menu(self):
        page = wx.Panel(self.activities)
        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(wx.StaticText(page, label='Menu inicial'), 0, wx.ALL, 8)
        self.start_menu = wx.ListBox(page, choices=start_menu_labels(self.views))
        self.start_menu.SetName('Menu inicial')
        self.start_menu.SetSelection(0)
        self.start_menu.Bind(wx.EVT_LISTBOX_DCLICK, self._activate_start_menu_item)
        self.start_menu.Bind(wx.EVT_KEY_DOWN, self._start_menu_key_down)
        self.start_menu.Bind(wx.EVT_LISTBOX, self._start_menu_item_selected)
        sizer.Add(self.start_menu, 1, wx.EXPAND | wx.ALL, 8)
        # Written, not spoken: the list already announces itself when focused.
        hint = wx.StaticText(page, label=start_menu_hint(getattr(self, 'shortcuts', None)))
        hint.SetName('Dica do menu inicial')
        hint.Wrap(300)
        sizer.Add(hint, 0, wx.EXPAND | wx.ALL, 8)
        page.SetSizer(sizer)
        self.activities.AddPage(page, 'Menu inicial')
        # Appended after the existing pages, whose indexes the frame relies on.
        self.start_menu_page = self.activities.GetPageCount() - 1

    def _start_menu_key_down(self, event):
        if event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not event.HasAnyModifiers():
            self._activate_start_menu_item()
            return
        event.Skip()

    def _start_menu_item_selected(self, event):
        event.Skip()
        play_sound('navegar')

    def _activate_start_menu_item(self, event=None):
        index = self.start_menu.GetSelection()
        if not 0 <= index < len(START_MENU_ITEMS):
            return
        play_sound('confirmar')
        _label, action, platform = START_MENU_ITEMS[index]
        if platform is not None and platform == getattr(self, '_active_name', None) and self.current() is not None:
            # Already on screen: the shortcut would reload its feed. Coming from
            # the menu means going back to the video that Voltar paused.
            self._return_to_player()
            return
        self._invoke_shortcut(action)

    def _refresh_start_menu(self):
        # Rewriting an unchanged item would make the screen reader read it again.
        for index, label in enumerate(start_menu_labels(self.views)):
            if self.start_menu.GetString(index) != label:
                self.start_menu.SetString(index, label)

    def _show_start_menu(self):
        # Silent on purpose: the focused list announces itself and keeps its item.
        self.activities.SetSelection(self.start_menu_page)
        self.start_menu.SetFocus()

    def _leave_start_menu(self):
        """Give the panel to the Player once a platform is on screen."""
        if self.activities.GetSelection() != self.start_menu_page:
            return
        # With the interface hidden, the feed plays behind the empty page too.
        if self._show_player_page():
            self._focus_player_top()
