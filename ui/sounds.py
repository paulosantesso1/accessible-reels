"""Short interface sounds: the app opening, menus, confirm, back, the search and its list."""
from __future__ import annotations

import os
import sys
from pathlib import Path

try:
    import winsound
except ImportError:  # Not on Windows: the sounds are simply skipped.
    winsound = None

SOUND_KINDS = ('abrir', 'navegar', 'confirmar', 'voltar', 'pesquisar', 'lista')
# Leaving a menu fires "closed" before the chosen command arrives, so the back
# sound waits this long for a command that would replace it with the confirm one.
MENU_CLOSE_DELAY_MS = 60


def sounds_directory() -> Path:
    """The sons folder next to the source, or inside the PyInstaller bundle."""
    bundle_root = getattr(sys, '_MEIPASS', None)
    root = Path(bundle_root) if bundle_root else Path(__file__).resolve().parent.parent
    return root / 'sons'


def sound_file(kind: str, directory: Path | None = None) -> Path | None:
    """The first WAV of the kind's folder, so the files kept there decide the sound."""
    if kind not in SOUND_KINDS:
        return None
    folder = (directory or sounds_directory()) / kind
    try:
        files = sorted(path for path in folder.iterdir() if path.suffix.lower() == '.wav')
    except OSError:
        return None
    return files[0] if files else None


def play(kind: str) -> None:
    """Play without waiting; a missing file or audio device is never an error."""
    # The suite builds real windows and walks their menus: it stays silent.
    if winsound is None or 'PYTEST_CURRENT_TEST' in os.environ:
        return
    path = sound_file(kind)
    if path is None:
        return
    try:
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except RuntimeError:
        pass


def stop_menu_back_sound(frame) -> None:
    """Silence the back sound a closing menu scheduled: it was not left with Esc."""
    timer = getattr(frame, '_menu_back_timer', None)
    if timer is not None:
        timer.Stop()
        frame._menu_back_timer = None


def popup_menu_sound(frame, chose: bool) -> None:
    """Sound for a popup menu that returned: its choice is not a frame command."""
    stop_menu_back_sound(frame)
    play('confirmar' if chose else 'voltar')


class MenuSoundsMixin:
    """Navigation, confirm and back sounds for the frame's native menus."""

    def _bind_menu_sounds(self):
        import wx
        self._menu_back_timer = None
        self.Bind(wx.EVT_MENU_HIGHLIGHT, self._menu_item_highlighted)
        self.Bind(wx.EVT_MENU_OPEN, self._menu_sound_opened)
        self.Bind(wx.EVT_MENU_CLOSE, self._menu_sound_closed)
        self.Bind(wx.EVT_MENU, self._menu_sound_command)

    def _cancel_menu_back_sound(self):
        timer, self._menu_back_timer = getattr(self, '_menu_back_timer', None), None
        if timer is not None:
            timer.Stop()
            return True
        return False

    def _menu_item_highlighted(self, event):
        event.Skip()
        # -1 is the highlight leaving the menu, not an item.
        if event.GetMenuId() != -1:
            play('navegar')

    def _menu_sound_opened(self, event):
        event.Skip()
        # Left and Right close one menu and open the next: that is not going back.
        self._cancel_menu_back_sound()

    def _menu_sound_closed(self, event):
        import wx
        event.Skip()
        self._cancel_menu_back_sound()
        self._menu_back_timer = wx.CallLater(MENU_CLOSE_DELAY_MS, self._menu_back_sound)

    def _menu_back_sound(self):
        self._menu_back_timer = None
        play('voltar')

    def _menu_sound_command(self, event):
        event.Skip()
        # Only a command chosen in an open menu: a shortcut key stays silent.
        if self._cancel_menu_back_sound():
            play('confirmar')
