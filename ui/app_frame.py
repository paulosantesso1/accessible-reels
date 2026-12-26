"""Accessible controls and embedded social pages in one application window."""
from __future__ import annotations

import os
import re
import shutil
import sys
import time
import threading
import ctypes
from ctypes import wintypes
from pathlib import Path
from urllib.parse import quote, quote_plus, urlsplit

import wx
import wx.html2 as html2

from app_logging import get_logger, log_directory
from webview_runtime import backend_version
from ui.webview_focus import EmbeddedFocusMixin
from ui.download_controls import DownloadControlsMixin
from ui.comment_sorting import (COMMENT_ORDERS, ORDER_ANNOUNCEMENTS, ORDER_UNAVAILABLE, comment_time_text,
                                find_posted_comment, order_has_data, sort_comments)
from ui.player_panel import LIVE_CHAT_ITEMS, PlayerPanelMixin, apply_player_result
from ui.search_panel import SEARCH_HELP, SearchPanelMixin, merge_search_results, search_done_message
from ui.start_menu import StartMenuMixin
from ui.sounds import MenuSoundsMixin, play as play_sound
from ui.webview_client import WebViewClient, PLATFORM_URLS, belongs_to_platform, same_page_target
from ui.video_link import parse_video_link
from ui.shortcuts import (MEDIA_ACTIONS, SEEK_SECONDS, SHORTCUT_DEFINITIONS, accelerator_specs,
                          action_shortcut, display_shortcut, load_shortcut_settings,
                          moved_shortcuts, save_shortcut_settings, set_shortcut, shortcut_to_windows)
from ui.nvda_announcer import speak_with_accessible_output, speak_with_nvda, raise_uia_notification
from tiktok.search import search_url, normalize_search_results, validate_search_result_url, LIBRARY_LIMIT
from instagram.search import normalize_reel_results, validate_reel_url
from youtube.search import normalize_youtube_results, validate_youtube_url
from kwai.search import normalize_kwai_results, validate_kwai_url
from tiktok.video_controls import VideoControlError
from updater import (UpdateError, announced_version, can_self_update, check_for_update, download_update,
                     launch_installer, mark_announced, normalize_version, remember_whats_new,
                     take_whats_new)
from app_version import APP_VERSION
from release_notes import has_seen_current_release, load_release_history, mark_current_release_seen

COMMANDS = {'next_video':'next', 'previous_video':'previous', 'toggle_playback':'toggle',
            'read_author':'author', 'read_follow_status':'author', 'read_description':'description', 'open_comments':'comments'}
logger = get_logger()

# WebView2/Chromium otherwise deprioritizes a renderer whose native window is
# minimized. Commands received through RegisterHotKey would then wait until the
# user restores Accessible Reels, which defeats global media controls.
BACKGROUND_WEBVIEW_ARGUMENTS = (
    '--disable-backgrounding-occluded-windows',
    '--disable-renderer-backgrounding',
    '--disable-background-timer-throttling',
)


# On Windows, Chromium separately tracks whether the host window is fully
# covered by another native window ("native window occlusion") and, when it
# is, treats the page as if it were a background tab regardless of the flags
# above: rendering stops and script is throttled. That's what let next/
# previous (which needs the page to actually render to confirm the feed
# advanced) time out, and the active video visibly freeze, whenever the
# window was minimized or covered -- not just unfocused.
DISABLED_WEBVIEW_FEATURES = ('HardwareMediaKeyHandling', 'CalculateNativeWinOcclusion')


def webview_browser_arguments(existing: str = '') -> str:
    """Keep the caller's WebView2 options while enabling background controls.

    Chromium's own media key handling is turned off: Accessible Reels registers those
    keys itself, and both reacting to one press would pause the video and skip it.
    """
    values = existing.split()
    for argument in BACKGROUND_WEBVIEW_ARGUMENTS:
        if argument not in values:
            values.append(argument)
    prefix = '--disable-features='
    index = next((i for i, value in enumerate(values) if value.startswith(prefix)), None)
    features = values[index][len(prefix):].split(',') if index is not None else []
    features += [feature for feature in DISABLED_WEBVIEW_FEATURES if feature not in features]
    combined = prefix + ','.join(feature for feature in features if feature)
    if index is None:
        values.append(combined)
    else:
        values[index] = combined
    return ' '.join(values)


def instagram_fallback_queries(query):
    """Return a few shorter keyword searches when Instagram rejects a phrase."""
    words = re.findall(r"[^\W_]+", str(query or ""), flags=re.UNICODE)
    ignored = {"a", "o", "as", "os", "e", "de", "da", "do", "das", "dos", "em", "no", "na", "um", "uma", "é"}
    keywords = [word for word in words if word.casefold() not in ignored]
    original = " ".join(words).casefold()
    candidates = (
        " ".join(keywords[:2]),
        " ".join(keywords[:3]),
        " ".join(keywords[-2:]),
    )
    unique = []
    for candidate in candidates:
        if candidate and candidate.casefold() != original and candidate.casefold() not in {item.casefold() for item in unique}:
            unique.append(candidate)
    return tuple(unique)


LIBRARY_NAMES = {'liked': 'curtidos', 'favorites': 'favoritos'}
LIBRARY_FIRST_BATCH = 10  # the network's first page is enough to open the list
LIBRARY_FIRST_WAIT = 6  # seconds to wait for the first batch before opening with what exists
YOUTUBE_LIKED_URL = 'https://www.youtube.com/playlist?list=LL'


def _copy_text_to_clipboard(text):
    """Store rendered Unicode text so it survives this process closing on Windows."""
    if sys.platform != 'win32':
        if not wx.TheClipboard.Open():
            return False
        try:
            return wx.TheClipboard.SetData(wx.TextDataObject(text))
        finally:
            wx.TheClipboard.Close()

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL
    if not user32.OpenClipboard(None):
        return False
    handle = None
    try:
        encoded = (text + '\0').encode('utf-16-le')
        handle = kernel32.GlobalAlloc(0x0002, len(encoded))
        if not handle:
            return False
        address = kernel32.GlobalLock(handle)
        if not address:
            return False
        ctypes.memmove(address, encoded, len(encoded))
        kernel32.GlobalUnlock(handle)
        if not user32.EmptyClipboard():
            return False
        if not user32.SetClipboardData(13, handle):
            return False
        handle = None
        return True
    finally:
        if handle:
            kernel32.GlobalFree(handle)
        user32.CloseClipboard()


def comment_list_label(index, count, text):
    """Return a short, useful name for one item in the native comments list."""
    compact = ' '.join(str(text or '').split())
    if len(compact) > 90:
        compact = compact[:87].rstrip() + '...'
    return f'Comentário {index} de {count}: {compact or "Sem texto disponível."}'


def comments_loaded_message(count, empty=None):
    """What a loaded comment list means. An empty one only says "no comments" when the page did."""
    if count:
        return f'{count} comentários carregados.'
    if empty == 'none':
        return 'Este vídeo ainda não tem comentários.'
    return ('Nenhum comentário apareceu na página. Se o vídeo tiver comentários, '
            'tente de novo ou confira pela página com F6.')


def comment_details_text(index, count, text, time=None, likes=None):
    """Expose the full selected comment in its own read-only field."""
    details = f'Comentário {index} de {count}\n\n{str(text or "").strip() or "Sem texto disponível."}'
    # Only what the network showed: no line is better than a made-up value.
    extras = []
    when = comment_time_text(time)
    if when:
        extras.append(f'Publicado: {when}')
    shown_likes = ' '.join(str(likes).split()) if likes is not None and not isinstance(likes, bool) else ''
    if shown_likes:
        extras.append(f'Curtidas: {shown_likes}')
    return details + ('\n\n' + '\n'.join(extras) if extras else '')


# wxPython exposes these event types without their binders.
EVT_WEBVIEW_NEWWINDOW_FEATURES = wx.PyEventBinder(html2.wxEVT_WEBVIEW_NEWWINDOW_FEATURES, 1)
EVT_WEBVIEW_WINDOW_CLOSE_REQUESTED = wx.PyEventBinder(html2.wxEVT_WEBVIEW_WINDOW_CLOSE_REQUESTED, 1)
SW_SHOWNOACTIVATE = 4
# How long a login window that came back to the platform may take to hand the
# result to the page and close itself.
LOGIN_RETURN_GRACE_MS = 4000
# After that the page is looked at again this often, this many times: TikTok may
# still be finishing the login, or asking for a verification.
LOGIN_CHECK_MS = 2000
LOGIN_CHECKS = 12
# A verification takes a person longer than that: go on looking, in silence.
LOGIN_LATE_CHECKS = 150
# Addresses where the platform is still asking for the account.
LOGIN_PATHS = ('/login', '/signup', '/accounts/')
# Longest comment each network's web page accepts.
COMMENT_LIMITS = {'TikTok': 150, 'Instagram': 2200, 'YouTube': 10000, 'Kwai': 500}
REPLY_LABEL = 'Responder ao comentário selecionado'
CANCEL_REPLY_LABEL = 'Cancelar resposta'
NEW_COMMENT_NAME = 'Escrever comentário para o vídeo atual. Enter publica após confirmação'
COMMENTS_LIST_NAME = ('Lista de comentários do vídeo atual. {reply} sobre um comentário '
                      'escreve uma resposta a esse comentário')


def prepare_comment(text, platform):
    """Return the single-line comment to publish, or raise ValueError with the reason."""
    comment = ' '.join(str(text or '').split())
    if not comment:
        raise ValueError('Digite um comentário antes de publicar.')
    limit = COMMENT_LIMITS.get(platform, min(COMMENT_LIMITS.values()))
    if len(comment) > limit:
        raise ValueError(f'O {platform} aceita até {limit} caracteres; o comentário tem {len(comment)}.')
    return comment


def keyboard_help_text(shortcuts=None):
    lines = ['Ajuda rápida de atalhos', '']
    lines.extend(f'{action_shortcut(item.action, shortcuts)} — {item.label}'
                 for item in SHORTCUT_DEFINITIONS)
    lines.extend(['F10 — Abrir a barra de menus',
                  ('Esc — Voltar ao player a partir de comentários, pesquisa ou chat da live; '
                   'num vídeo aberto de uma lista, voltar à lista; sem rede aberta, voltar ao menu inicial')])
    return '\n'.join(lines) + '\n'


def webview_profile_path(*, local_app_data=None, frozen=None, source_root=None):
    """Return one stable WebView2 profile and migrate the former source profile."""
    local_root = Path(local_app_data or os.environ.get('LOCALAPPDATA') or Path.home())
    profile = local_root / 'Accessible Reels' / 'webview_profile'
    is_frozen = getattr(sys, 'frozen', False) if frozen is None else frozen
    project_root = Path(__file__).resolve().parents[1] if source_root is None else Path(source_root)
    legacy = project_root / 'data' / 'webview_profile'
    if not is_frozen and not profile.exists() and legacy.exists():
        try:
            profile.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(legacy, profile)
        except OSError:
            # Preserving the known logged-in profile is better than silently
            # starting an empty session when migration is temporarily blocked.
            return legacy
    profile.mkdir(parents=True, exist_ok=True)
    return profile


class ReleaseNotesDialog(wx.Dialog):
    """A readable, persistent history for keyboard and screen-reader users."""

    def __init__(self, parent, text):
        super().__init__(parent, title=f'Novidades e histórico — {APP_VERSION}', size=(680, 560))
        root = wx.BoxSizer(wx.VERTICAL)
        self.notes = wx.TextCtrl(self, value=text, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2)
        self.notes.SetName(f'Novidades e histórico de versões, começando pela versão {APP_VERSION}')
        self.notes.SetInsertionPoint(0)
        close = wx.Button(self, wx.ID_OK, '&Fechar novidades')
        close.SetName('Fechar novidades')
        close.SetDefault()
        self.SetEscapeId(wx.ID_OK)
        root.Add(self.notes, 1, wx.EXPAND | wx.ALL, 10)
        root.Add(close, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        self.SetSizer(root)
        self.CentreOnParent()
        self.notes.SetFocus()


class MainFrame(DownloadControlsMixin, EmbeddedFocusMixin, StartMenuMixin, PlayerPanelMixin, SearchPanelMixin,
                MenuSoundsMixin, wx.Frame):
    def __init__(self, *, auto_open=False):
        super().__init__(None, title='Accessible Reels', size=(1180, 850))
        os.environ['WEBVIEW2_USER_DATA_FOLDER'] = str(webview_profile_path())
        os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = webview_browser_arguments(
            os.environ.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', '')
        )
        self.views, self.clients, self.platform_data = {}, {}, {}
        self._active_name = 'TikTok'
        self._library_worker = None
        self._pending_page_focus = None
        self._closing_app = False
        self._login_windows = set()
        self.initialize_downloads()
        self._update_checking = False
        self.auto_scroll_enabled = False
        self._restore_position = None
        self._live_chat_open = False
        self._load_window_settings()
        self.Bind(html2.EVT_WEBVIEW_SCRIPT_MESSAGE_RECEIVED, self._on_webview_message)
        self._registered_hotkeys = set()
        self._registered_hotkey_actions = set()
        self._accelerator_ids = {}
        self._system_hotkey_ids = {}
        self.shortcuts, self.global_shortcuts = load_shortcut_settings()
        self._results = ()
        self._search_progress_timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_search_progress, self._search_progress_timer)
        self.CreateStatusBar()
        self._build_menu_bar()
        self.panel = wx.Panel(self)
        layout = wx.BoxSizer(wx.VERTICAL)
        self.network = wx.RadioBox(self.panel, choices=['TikTok', 'Instagram', 'YouTube', 'Kwai'])
        self.network.Hide()
        session_row = wx.BoxSizer(wx.VERTICAL)
        self.platform_field = wx.StaticText(self.panel, label='')
        self.platform_field.SetName('Plataforma ativa')
        session_row.Add(self.platform_field, 0, wx.EXPAND | wx.BOTTOM, 3)
        layout.Add(session_row, 0, wx.EXPAND | wx.ALL, 8)
        self.status_field = wx.StaticText(self.panel, label='Pronto.')
        self.status_field.SetName('Status do aplicativo')
        layout.Add(self.status_field, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 6)
        row = wx.BoxSizer(wx.HORIZONTAL)
        side = wx.BoxSizer(wx.VERTICAL)
        # Above the screens: the feed and the account's lists are tabs of one level.
        side.Add(self._build_player_tabs(self.panel), 0, wx.EXPAND | wx.BOTTOM, 4)
        # Simplebook keeps secondary screens available without permanent tabs.
        self.activities = wx.Simplebook(self.panel, size=(350, -1))
        self.activities.SetMinSize((330, -1))
        self.activities.SetName('Painel atual: player, comentários, pesquisa ou chat da live')
        self.activities.Bind(wx.EVT_BOOKCTRL_PAGE_CHANGED, self._sync_player_tabs)
        side.Add(self.activities, 1, wx.EXPAND)
        row.Add(side, 0, wx.EXPAND | wx.ALL, 5)
        self.content = wx.BoxSizer(wx.VERTICAL)
        self.hint = wx.StaticText(self.panel, label='Use Ctrl+1 para abrir TikTok, Ctrl+2 para Instagram, Ctrl+3 para YouTube ou Ctrl+4 para Kwai. A sessão salva será reutilizada quando disponível. F2 abre as Configurações.')
        self.content.Add(self.hint, 0, wx.ALL, 8)
        row.Add(self.content, 1, wx.EXPAND | wx.ALL, 5)
        layout.Add(row, 1, wx.EXPAND)
        self.panel.SetSizer(layout)
        outer = wx.BoxSizer(wx.VERTICAL)
        outer.Add(self.panel, 1, wx.EXPAND)
        self.SetSizer(outer)
        self._build_player()
        self._build_comments()
        self._build_search()
        self._build_live_chat()
        self._build_start_menu()
        self._build_hidden_page()
        self._configure_accelerators()
        self.activities.SetSelection(self.start_menu_page)
        self._sync_player_tabs()
        self.Bind(wx.EVT_HOTKEY, self._on_system_hotkey)
        self.Bind(wx.EVT_ACTIVATE, self._activation_changed)
        self.Bind(wx.EVT_ICONIZE, self._on_iconize)
        self.Bind(wx.EVT_CLOSE, self._closing)
        self.Bind(wx.EVT_CHAR_HOOK, self._plain_shortcuts)
        self.Bind(wx.EVT_MENU_OPEN, self._sync_live_menu)
        self._bind_menu_sounds()
        self.SetBackgroundColour(wx.SystemSettings.GetColour(wx.SYS_COLOUR_BTNFACE))
        self._refresh_session_controls()
        # Nothing is spoken here: the focused list announces itself, and a status
        # message would talk over it.
        self.SetStatusText('Pronto.')
        self.start_menu.SetFocus()
        play_sound('abrir')
        
        from updater import can_self_update
        if can_self_update():
            wx.CallLater(2000, self._check_for_updates)

        wx.CallLater(600, self._show_new_release_notes_if_needed)

        # The download engine (yt-dlp) refreshes itself in the background, without a dialog.
        from video_download import auto_update_ytdlp
        wx.CallLater(3000, auto_update_ytdlp)
        
        wx.CallAfter(self.show_whats_new)

        if auto_open:
            self._select_platform('TikTok')
            wx.CallAfter(self.open_network)

    def _on_search_progress(self, event):
        if self.search_progress.IsShown():
            self.search_progress.Pulse()

    def _set_search_loading(self, loading):
        """Show a non-auditory progress indicator for network collection."""
        self._search_loading = bool(loading)
        self.search_progress_label.Show(loading)
        self.search_progress.Show(loading)
        if loading:
            self.search_progress.Pulse()
            self._search_progress_timer.Start(120)
        else:
            self._search_progress_timer.Stop()
        self.search_progress.GetParent().Layout()

    def _build_menu_bar(self):
        bar = wx.MenuBar()
        # Menu accelerators use wx's canonical key names; the settings list and
        # accessible controls present the localized names separately.
        key = lambda action: self.shortcuts[action].replace('Comma', ',').replace('Period', '.')
        platform = wx.Menu()
        self._append_menu_item(platform, 'Abrir ou mostrar TikTok', lambda event: self._open_platform('TikTok'), key('select_tiktok'))
        self._append_menu_item(platform, 'Abrir ou mostrar Instagram', lambda event: self._open_platform('Instagram'), key('select_instagram'))
        self._append_menu_item(platform, 'Abrir ou mostrar YouTube', lambda event: self._open_platform('YouTube'), key('select_youtube'))
        self._append_menu_item(platform, 'Abrir ou mostrar Kwai', lambda event: self._open_platform('Kwai'), key('select_kwai'))
        platform.AppendSeparator()
        self._append_menu_item(platform, 'Abrir link...', self.open_link, key('open_link'))
        self._append_menu_item(platform, 'Voltar aos resultados da pesquisa', self.return_to_results, key('return_results'))
        # No key of its own: the platform's own shortcut, pressed again, does this.
        self._append_menu_item(platform, 'Voltar ao feed', self.home)
        self._append_menu_item(platform, 'Voltar ao menu inicial', lambda event: self.back_to_start_menu(),
                               key('back_to_start_menu'))
        platform.AppendSeparator()
        self._append_menu_item(platform, 'Meus vídeos curtidos (TikTok)', lambda event: self.open_library('liked'), key('open_liked'))
        self._append_menu_item(platform, 'Meus vídeos favoritos (TikTok)', lambda event: self.open_library('favorites'), key('open_favorites'))
        platform.AppendSeparator()
        self._append_menu_item(platform, 'Recarregar página', self.reload)
        bar.Append(platform, '&Plataforma')

        player = wx.Menu()
        for label, action in [
            ('Vídeo anterior', 'previous_video'), ('Reproduzir ou pausar', 'toggle_playback'),
            ('Próximo vídeo', 'next_video'), ('Atualizar detalhes', 'refresh_info'),
            ('Voltar 30 segundos', 'seek_back_30'), ('Avançar 30 segundos', 'seek_forward_30'),
            ('Diminuir volume', 'volume_down'), ('Aumentar volume', 'volume_up'),
            ('Diminuir velocidade', 'speed_down'), ('Aumentar velocidade', 'speed_up'),
            ('Ativar ou desativar mudo', 'toggle_mute'),
            ('Ativar ou desativar rolagem automática', 'toggle_auto_scroll'),
        ]:
            self._append_menu_item(player, label, lambda event, a=action: self.dispatch(a), key(action))
        # Called directly: it changes this window, not the page, so it is no page action.
        # Also the way back to the controls when the interface is hidden.
        self._append_menu_item(player, 'Ocultar ou mostrar a interface', lambda event: self.toggle_interface(),
                               key('toggle_interface'))
        bar.Append(player, '&Player')

        actions = wx.Menu()
        for label, action in [
            ('Curtir ou descurtir', 'toggle_like'), ('Salvar ou remover dos salvos', 'toggle_favorite'),
            ('Copiar link', 'copy_link'), ('Não tenho interesse', 'not_interested'),
            ('Comentários', 'open_comments'),
        ]:
            self._append_menu_item(actions, label, lambda event, a=action: self.dispatch(a), key(action))
        self._set_up_live_menu(actions, [
            self._append_menu_item(actions, label, lambda event, a=action: self.dispatch(a), key(action))
            for action, label in LIVE_CHAT_ITEMS])
        bar.Append(actions, '&Ações')

        help_menu = wx.Menu()
        self._append_menu_item(help_menu, 'Ajuda rápida de atalhos', self.show_keyboard_help, key('show_help'))
        self._append_menu_item(help_menu, 'Novidades e histórico de versões', self.show_release_notes)
        self._append_menu_item(help_menu, 'Verificar atualizações', self.on_check_for_updates)
        self._append_menu_item(help_menu, 'Abrir pasta de logs para suporte', self.open_log_folder)
        help_menu.AppendSeparator()
        self._append_menu_item(help_menu, 'Verificar runtime incluído...', self.install_webview2_runtime)

        help_menu.AppendSeparator()
        self._append_menu_item(help_menu, 'Sair', lambda event: self.Close(), key('exit'))
        settings = wx.Menu()
        self._append_menu_item(settings, 'Abrir configurações...', lambda event: self.dispatch('open_settings'), key('open_settings'))
        settings.AppendSeparator()
        self._append_menu_item(settings, 'Baixar vídeo atual', self.start_video_download, key('download_video'))
        self._append_menu_item(settings, 'Baixar áudio do vídeo atual', self.start_audio_download, key('download_audio'))
        self._append_menu_item(settings, 'Baixar todos os vídeos da lista...', self.start_list_download, key('download_list'))
        self._append_menu_item(settings, 'Escolher pasta de downloads...', self.choose_download_folder)
        self._append_menu_item(settings, 'Abrir pasta de downloads', self.open_download_folder)
        bar.Append(settings, '&Configurações')
        bar.Append(help_menu, 'A&juda')
        self.SetMenuBar(bar)

    def open_default_apps(self, event=None):
        """Let the user choose Accessible Reels as browser so shared video links open here."""
        from link_router import open_default_apps_settings
        try:
            open_default_apps_settings()
        except OSError:
            logger.exception('Could not open default apps settings')
            self.status('Não foi possível abrir as configurações de aplicativos padrão do Windows.')
            return
        self.status('Em Aplicativos padrão, escolha Accessible Reels para os protocolos HTTP e HTTPS. '
                    'Links que não forem de vídeo continuam abrindo no seu navegador anterior.')

    def attach_link_server(self, server):
        """Receive links sent by other launches, such as a link clicked in WhatsApp."""
        self._link_server = server
        if server:
            server.set_handler(lambda message: wx.CallAfter(self.receive_external_request, message))

    def receive_external_request(self, message):
        if self._closing_app:
            return
        if self.IsIconized():
            self.Iconize(False)
        self._restore_offscreen_position()
        self.Show()
        self.Raise()
        if message.get('action') == 'open':
            self.open_video_link(message.get('url', ''))

    def open_log_folder(self, event=None):
        """Open the local, user-controlled diagnostic files for sharing."""
        folder = log_directory()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if sys.platform == 'win32':
                os.startfile(str(folder))
            else:
                wx.LaunchDefaultBrowser(folder.as_uri())
        except OSError:
            self.status('Não foi possível abrir a pasta de logs.')
            logger.exception('Could not open support log folder')
            return
        self.status('Pasta de logs aberta. Envie o arquivo accessible-reels.log ao suporte.')

    def _append_menu_item(self, menu, label, handler, shortcut=''):
        item = menu.Append(wx.ID_ANY, label + (f'\t{shortcut}' if shortcut else ''))
        self.Bind(wx.EVT_MENU, handler, item)
        return item

    def _select_platform(self, name):
        self.network.SetStringSelection(name)
        self.select_network()

    def _open_platform(self, name):
        was_active = (self._active_name == name and self.current() is not None)
        self._select_platform(name)
        if self.network.GetStringSelection() == name:
            if was_active:
                # From a list or the comments the Player has to come back too; on the
                # Player and on the tabs the focus is already where it belongs.
                self.home(keep_focus=self.activities.GetSelection() == 0 or self.player_tabs.HasFocus())
            else:
                self.open_network()

    def open_library(self, kind):
        """List the logged-in account's liked (TikTok, YouTube Shorts) or saved (TikTok) videos."""
        if self._closing_app or kind not in LIBRARY_NAMES:
            return
        if self._active_name == 'YouTube':
            self._open_youtube_library(kind)
            return
        if self._active_name == 'Instagram':
            self.status('O Instagram não permite listar os vídeos curtidos ou salvos. '
                        'Use Ctrl+1 para o TikTok ou Ctrl+3 para o YouTube.')
            return
        ready = self._show_library_screen('TikTok', kind, PLATFORM_URLS['TikTok'],
                                          lambda: self.dispatch('own_profile', kind))
        if ready is None:
            return
        self._tab_news(f'Carregando seus vídeos {LIBRARY_NAMES[kind]} do TikTok...')
        if not ready:
            self._read_known_profile(kind)
        elif not self.clients['TikTok'].read_own_profile(lambda url: self._own_profile_read(kind, url)):
            self._own_profile_read(kind, None)

    def _show_library_screen(self, name, kind, url, after_load=None):
        """Put the empty list on screen at once, whatever the visible page is doing.

        True when the platform's page was already open: it is kept, silent, and
        the list comes from a hidden page. False when it had to be opened at
        `url`. None when the platform could not be shown.
        """
        self._cancel_library()
        self._library_requested = time.monotonic()
        if getattr(self, '_live_chat_open', False) is True:
            self._close_live_chat(notify=False)
        client = self.clients.get(name)
        ready = client is not None and client.ready
        self.network.SetStringSelection(name)
        previous = self.platform_data.get(name, {}).get('player_tab')
        if name in self.platform_data:
            # Before anything is redrawn, or the tab being opened would jump back.
            self.platform_data[name]['player_tab'] = kind
        if ready:
            self.open_network(quiet=True)
        else:
            self._open_library_page(name, url, after_load)
        if self._active_name != name or name not in self.clients:
            if name in self.platform_data:
                self.platform_data[name]['player_tab'] = previous
            return None
        self.platform_data[name]['player_tab'] = kind
        self._reset_library_state(name)
        self._await_library(kind)
        if ready:
            # The video on screen stops, as in a search.
            self.clients[name].set_active(False)
        return ready

    def _open_library_page(self, name, url, after_load):
        self.open_network(
            url=url,
            after_load=lambda: after_load()
            if after_load and self._active_name == name and not self._closing_app else None,
            quiet=True,
        )

    def _own_profile_read(self, kind, profile_url):
        """The open page told whose account it is, or the feed is loaded to ask there."""
        if (self._closing_app or not self._list_on_screen('TikTok')
                or self.platform_data['TikTok'].get('player_tab') != kind):
            return
        if profile_url:
            self.platform_data['TikTok']['own_profile_url'] = profile_url
            self._start_library_worker('TikTok', kind, profile_url)
        elif self.clients['TikTok'].pending:
            # Leaving the page now would report that command as a failure.
            wx.CallLater(300, self._own_profile_read, kind, None)
        else:
            self._open_library_page('TikTok', PLATFORM_URLS['TikTok'],
                                    lambda: self.dispatch('own_profile', kind))
            self._read_known_profile(kind)

    def _read_known_profile(self, kind):
        """Start with the profile found earlier in this session while the page loads.

        The page still confirms it, and another account makes the reading start over.
        """
        known = self.platform_data['TikTok'].get('own_profile_url')
        if known:
            self.platform_data['TikTok']['library_guess'] = known
            # The visible page stays active: it still has to answer whose account it is.
            self._start_library_worker('TikTok', kind, known, silence=False)

    def _open_youtube_library(self, kind):
        """Liked Shorts, listed by a hidden page while the visible one stays where it is."""
        if kind != 'liked':
            self.status('No YouTube Shorts só existe a lista de curtidos. Use Alt+Shift+L.')
            return
        if self._show_library_screen('YouTube', kind, YOUTUBE_LIKED_URL) is None:
            return
        self._tab_news('Carregando os Shorts que você curtiu no YouTube...')
        # The address is always the same, so nothing has to be read from the page first.
        self._start_library_worker('YouTube', kind, YOUTUBE_LIKED_URL)

    def _reopen_library(self, kind):
        """Show again a list this session already has, where the person left it. True when shown.

        The tab's list being read, or one read to its end and unchanged since,
        comes back without loading; the shortcut still loads it anew.
        """
        name = self._active_name
        data = self.platform_data.get(name, {})
        client = self.clients.get(name)
        current = data.get('library') == kind and data.get('results')
        results = data.get('results') if current else data.get('library_lists', {}).get(kind)
        if not results or client is None or not client.ready or client.pending:
            return False
        if getattr(self, '_live_chat_open', False) is True:
            self._close_live_chat(notify=False)
        if not current:
            self._cancel_library()
            self._set_search_loading(False)
            data.update(library=kind, results=results,
                        result_index=data.get('library_positions', {}).get(kind, 0))
        for key in ('search_url', 'profile_list', 'library_unconfirmed'):
            data.pop(key, None)
        data.update(player_tab=kind, is_list_mode=False)
        # The video on screen stops, as when the list is opened.
        client.set_active(False)
        self._restore_fields()
        self._show_list_screen(kind)
        hint = 'Seta para baixo entra na lista.' if self.player_tabs.HasFocus() else 'Enter abre um vídeo.'
        self._tab_news(f'{len(results)} vídeos {LIBRARY_NAMES[kind]}. {hint}')
        return True

    def _reset_library_state(self, name):
        data = self.platform_data[name]
        data['results'] = ()
        data['result_index'] = 0
        data['is_list_mode'] = False
        for key in ('search_url', 'profile_list', 'library', 'library_unconfirmed'):
            data.pop(key, None)
        self._restore_fields()
        self._show_list_screen(data.get('player_tab'))
        self._set_search_loading(True)

    def _start_library_worker(self, name, kind, profile_url, silence=True):
        """List the account's tab on a hidden page, so videos can be opened meanwhile."""
        from ui.background_library import BackgroundLibrary
        if silence:
            # The page that was only used to find the list must be silent.
            self.clients[name].set_active(False)
        self._cancel_library()
        logger.info('Library timing: platform=%s kind=%s profile_ready at=%.1fs', name, kind,
                    self._library_since_request())
        try:
            worker = BackgroundLibrary(
                self.panel, kind, profile_url,
                lambda w, raw, done: self._library_update(w, name, kind, raw, done),
                lambda w, message: self._library_error(w, name, kind, message),
                platform=name, fast_until=LIBRARY_FIRST_BATCH,
            )
            self._library_worker = worker
            before = wx.Window.FindFocus()
            worker.start()
            wx.CallAfter(self._keep_focus, before)
        except Exception:
            logger.exception('Could not start the liked/saved list worker')
            self._library_worker = None
            self._set_search_loading(False)
            self.status('Não foi possível carregar a lista.')

    def _library_since_request(self):
        requested = getattr(self, '_library_requested', None)
        return time.monotonic() - requested if requested else 0.0

    def _cancel_library(self):
        worker = getattr(self, '_library_worker', None)
        self._library_worker = None
        if worker:
            worker.close()

    def _library_update(self, worker, name, kind, raw, finished):
        if worker is not self._library_worker or self._closing_app:
            return
        data = self.platform_data.get(name)
        if data is None:
            return
        normalize = normalize_youtube_results if name == 'YouTube' else normalize_kwai_results if name == 'Kwai' else normalize_search_results
        results = normalize(raw, LIBRARY_LIMIT)
        label = LIBRARY_NAMES[kind]
        first = data.get('library') != kind
        if first and self._give_up_unopened_list(name):
            return
        if first and data.get('library_guess'):
            # Read from a profile remembered earlier: shown only once the page confirms the account.
            data['library_unconfirmed'] = (worker, raw, finished)
            self.SetStatusText(f'Carregando seus vídeos {label}: {len(raw)}...')
            return
        waited = time.monotonic() - getattr(worker, 'created', time.monotonic())
        if (first and len(results) < LIBRARY_FIRST_BATCH and not finished
                and not (results and waited >= LIBRARY_FIRST_WAIT)):
            self.SetStatusText(f'Carregando seus vídeos {label}: {len(results)}...')
            return
        if finished:
            self._library_worker = None
            # Read to its end: the tab shows it again as it is, until a like or save changes it.
            data.setdefault('library_lists', {})[kind] = results
        data['library'] = kind
        grown = len(results) > len(data.get('results', ()))
        if first or grown:
            data['results'] = results
            if self._active_name == name:
                self._show_library_results(results, first)
        if first or finished:
            logger.info('Library timing: platform=%s kind=%s %s results=%d at=%.1fs', name, kind,
                        'list_shown' if first else 'list_complete', len(results), self._library_since_request())
        if first:
            data['result_index'] = 0
            self._set_search_loading(False)
            self.clients[name].set_active(False)
            self._show_list_screen(kind)
            hint = self._take_focus_for_list()
            if results:
                play_sound('lista')
            if not results:
                self.status(f'Nenhum vídeo {label[:-1]} encontrado. A lista pode estar vazia, '
                            'privada ou exigir login (F6).')
                return
            undo = 'Alt+F remove dos favoritos' if kind == 'favorites' else 'Alt+L descurte'
            if finished:
                self.status(f'{len(results)} vídeos {label}. {hint}Enter abre um vídeo; nele, {undo}. '
                            'Ctrl+Shift+L baixa todos.')
            else:
                self.status(f'{len(results)} primeiros vídeos {label}. O restante carrega sozinho. '
                            f'{hint}Enter abre um vídeo; nele, {undo}.')
        elif finished:
            message = f'Lista completa: {len(results)} vídeos {label}. Ctrl+Shift+L baixa todos.'
            if len(results) >= LIBRARY_LIMIT:
                message += f' A lista mostra no máximo {LIBRARY_LIMIT} vídeos.'
            self._list_news(name, message)
        elif grown:
            self.SetStatusText(f'Carregando seus vídeos {label}: {len(results)}...')

    def _keep_focus(self, before):
        """Creating the hidden page must not move the focus the person had.

        Only a focus that went nowhere useful is brought back; one the person moved stays.
        """
        if self._closing_app or before is None or not before.IsShownOnScreen():
            return
        focused = wx.Window.FindFocus()
        if focused is None or focused is self.panel:
            logger.info('Library focus: taken back from=%s', focused.GetName() if focused else None)
            before.SetFocus()

    def _show_library_results(self, results, replace):
        """Append new cards to the visible list without disturbing the user's position."""
        current = tuple(self._results)
        if not replace and results[:len(current)] == current:
            for item in results[len(current):]:
                self.results_list.Append(item.label)
            self._results = results
            return
        self._results = results
        self.results_list.Set([item.label for item in results])
        if results:
            self.results_list.SetSelection(0)

    def _library_error(self, worker, name, kind, message):
        if worker is not self._library_worker or self._closing_app:
            return
        self._library_worker = None
        data = self.platform_data.get(name, {})
        self._set_search_loading(False)
        if data.get('library') == kind and data.get('results'):
            self._list_news(name, f'Não foi possível carregar o restante da lista: {message} '
                                  f'{len(data["results"])} vídeos disponíveis.')
        elif self._list_on_screen(name):
            self._platform_error(name, message)

    def toggle_auto_scroll(self, event=None):
        self.auto_scroll_enabled = not getattr(self, 'auto_scroll_enabled', False)
        if self.auto_scroll_enabled:
            self.status("Rolagem automática ativada. Use Alt+R para desativar.")
            self._start_dynamic_timer()
        else:
            self.status("Rolagem automática desativada.")

    def _start_dynamic_timer(self):
        if not getattr(self, 'auto_scroll_enabled', False) or not self.current():
            return
        
        js_code = """
        (function() {
            if (!window.__accessibleAutoScrollWatch) {
                // Chromium throttles a background/occluded window's
                // setInterval and setTimeout timers, so a 200ms poll can
                // stall for seconds (or longer) while the app isn't
                // focused -- even though the active platform's video
                // itself keeps playing in that state (see audio_guard.js).
                // 'timeupdate' is fired by the media pipeline as the video
                // actually plays, not by a JS timer, so it isn't subject
                // to that throttling.
                const maybeAdvance = video => {
                    if (video.dataset.autoScrolled || video.duration <= 0) return;
                    if ((video.duration - video.currentTime) > 0.2) return;
                    video.dataset.autoScrolled = 'true';
                    // The platform loops this video itself right at this
                    // point rather than firing a real 'ended' (that's why
                    // this watches for the video nearing its end instead
                    // of a plain 'ended' listener). Asking to advance in
                    // the middle of that, especially while the app window
                    // is in the background, caught next/previous while the
                    // page was still mid-transition and it handled that far
                    // less reliably than a request arriving a moment later
                    // -- a manual next/previous pressed right after this
                    // one failed and got queued behind it succeeded as
                    // soon as its turn came. Give the platform a moment to
                    // settle its own loop first.
                    setTimeout(() => window.chrome.webview.postMessage('auto_scroll_next'), 500);
                };

                const watched = new WeakSet();
                const watch = video => {
                    if (watched.has(video)) return;
                    watched.add(video);
                    video.addEventListener('timeupdate', () => maybeAdvance(video));
                };
                // The feed replaces/adds <video> elements as it scrolls;
                // watch new ones as they appear.
                new MutationObserver(records => {
                    for (const record of records) {
                        for (const node of record.addedNodes) {
                            if (!(node instanceof Element)) continue;
                            if (node instanceof HTMLVideoElement) watch(node);
                            node.querySelectorAll?.('video').forEach(watch);
                        }
                    }
                }).observe(document, {childList: true, subtree: true});
                window.__accessibleAutoScrollWatch = watch;
            }
            // Re-sweep every time this runs (toggling auto-scroll on, a
            // manual next/previous, or the window regaining focus): the
            // page can be suspended while unfocused, and a video element
            // the feed swapped in during that time could be missed by the
            // MutationObserver above, which is suspended right along with
            // it. watch() is a no-op for an already-watched element.
            document.querySelectorAll('video').forEach(window.__accessibleAutoScrollWatch);
        })();
        """
        try:
            # RunScript (synchronous) blocks the UI thread until WebView2
            # answers, which it won't do promptly while its renderer is
            # suspended (window unfocused/occluded) -- and this same method
            # is re-run 1.5s after every dispatch()'d next/previous/toggle,
            # including ones from the global media-key hotkeys. That made a
            # media key stall the whole app (hotkeys included) until the
            # window regained focus. RunScriptAsync doesn't wait for a
            # reply; nothing here needs the result.
            self.current().RunScriptAsync(js_code)
        except Exception as e:
            logger.error(f"Erro ao injetar auto-scroll: {e}")

    def _on_webview_message(self, event):
        event.Skip()
        message = event.GetString()

        # This handler is bound once on the frame and receives messages
        # bubbled from every embedded platform webview, not just the active
        # one. The auto-scroll interval injected into a backgrounded
        # platform is never torn down when the user switches platforms
        # (Ctrl+1/2/3) or turns auto-scroll off mid-video, so without this
        # check a video finishing off-screen could advance the wrong,
        # currently active platform.
        if event.GetEventObject() is not self.current():
            return

        if message == "auto_scroll_next" and getattr(self, 'auto_scroll_enabled', False):
            self.dispatch('next_video')
            return

        if message and '"type":"live_chat"' in message.replace(' ', ''):
            try:
                data = json.loads(message)
                text = data.get('text')
                if text and getattr(self, '_live_chat_open', False):
                    self._on_live_chat_incoming(text)
            except Exception as error:
                logger.warning('Erro ao processar mensagem live_chat: %s', error)

    def on_check_for_updates(self, event=None):
        self._check_for_updates(manual=True)

    def _check_for_updates(self, manual=False):
        if self._update_checking:
            if manual:
                self.status('A verificação de atualizações já está em andamento.')
            return
        self._update_checking = True
        threading.Thread(target=self._update_worker, args=(manual,), daemon=True).start()

    def _update_worker(self, manual):
        try:
            info = check_for_update()
        except UpdateError as error:
            wx.CallAfter(self._finish_update_check, manual, None, str(error))
            return
        wx.CallAfter(self._finish_update_check, manual, info, '')

    def _finish_update_check(self, manual, info, error):
        self._update_checking = False
        if error:
            if manual:
                wx.MessageBox(error, 'Atualizações', wx.OK | wx.ICON_ERROR, self)
            return
        if not info:
            if manual:
                wx.MessageBox('Você já está na versão mais recente.', 'Atualizações', wx.OK | wx.ICON_INFORMATION, self)
            return
        if not can_self_update():
            if manual:
                wx.MessageBox('Há uma nova versão no GitHub. A instalação automática está disponível no aplicativo instalado para Windows.',
                              'Atualizações', wx.OK | wx.ICON_INFORMATION, self)
            return
        # The update is offered once per version. Later launches only note it in
        # the status bar, so opening the app goes straight to the home screen.
        if not manual and announced_version() == normalize_version(info.latest_version):
            self.status(f'Versão {info.latest_version} disponível. Use Ajuda, Verificar atualizações para instalar.')
            return
        mark_announced(info.latest_version)
        message = (f'Versão {info.latest_version} disponível.\n\nDeseja baixar e instalar agora? '
                   'As novidades serão exibidas na primeira abertura depois da instalação.')
        if wx.MessageBox(message, 'Atualizações', wx.YES_NO | wx.ICON_INFORMATION, self) == wx.YES:
            threading.Thread(target=self._download_update_worker, args=(info,), daemon=True).start()

    def show_whats_new(self):
        """Show the changelog once, on the first launch after an update was installed."""
        entry = take_whats_new()
        if entry:
            version, notes = entry
            body = notes or 'Sem notas para esta versão.'
            wx.MessageBox(f'Novidades da versão {version}\n\n{body}',
                          'Novidades', wx.OK | wx.ICON_INFORMATION, self)

    def _download_update_worker(self, info):
        try:
            wx.CallAfter(self.status, 'Baixando e validando a atualização...')
            installer = download_update(info)
            wx.CallAfter(self._launch_update, installer, info)
        except UpdateError as error:
            wx.CallAfter(wx.MessageBox, str(error), 'Atualizações', wx.OK | wx.ICON_ERROR, self)

    def _launch_update(self, installer, info):
        remember_whats_new(info)
        try:
            launch_installer(installer)
        except UpdateError as error:
            wx.MessageBox(str(error), 'Atualizações', wx.OK | wx.ICON_ERROR, self)
            return
        self.Close()

    def install_webview2_runtime(self, event=None):
        if html2.WebView.IsBackendAvailable(html2.WebViewBackendEdge):
            wx.MessageBox('O Microsoft Edge WebView2 Runtime já está disponível neste computador.',
                          'WebView2 Runtime', wx.OK | wx.ICON_INFORMATION, self)
            return
        logger.error('WebView2 backend unavailable: wx=%s folder=%s',
                     wx.version(), os.environ.get('WEBVIEW2_BROWSER_EXECUTABLE_FOLDER'))
        wx.MessageBox('Não foi possível carregar o runtime. Reinstale o Accessible Reels '
                      'usando o instalador completo e envie os logs se o problema persistir.',
                      'WebView2 Runtime', wx.OK | wx.ICON_ERROR, self)


    def _build_comments(self):
        page = wx.Panel(self.activities)
        sizer = wx.BoxSizer(wx.VERTICAL)
        shortcuts = getattr(self, 'shortcuts', None)
        reply_key = action_shortcut('return_results', shortcuts)
        write_key = action_shortcut('write_comment', shortcuts)
        # Before the list in the Tab order, and before the list's own label: a
        # native control takes its name from the text created right before it.
        sizer.Add(wx.StaticText(page, label='Ordenar comentários:'), 0, wx.LEFT | wx.TOP, 5)
        self.comment_order_choice = wx.Choice(page, choices=[label for label, _key in COMMENT_ORDERS])
        self.comment_order_choice.SetName('Ordenar comentários')
        self.comment_order_choice.SetSelection(0)
        self.comment_order_choice.Bind(wx.EVT_CHOICE, self._comment_order_changed)
        self.comment_order_choice.Bind(wx.EVT_KEY_DOWN, self._keep_tab_in_app)
        sizer.Add(self.comment_order_choice, 0, wx.EXPAND | wx.ALL, 5)
        self._comment_order = COMMENT_ORDERS[0][1]
        sizer.Add(wx.StaticText(page, label=f'Comentários do vídeo atual ({reply_key} sobre um comentário responde a ele):'),
                  0, wx.ALL, 5)
        self.comments_list = wx.ListBox(page, style=wx.LB_SINGLE)
        self.comments_list.SetName(COMMENTS_LIST_NAME.format(reply=reply_key))
        self.comments_list.Bind(wx.EVT_LISTBOX, self._comment_selected)
        self.comments_list.Bind(wx.EVT_KEY_DOWN, self._keep_tab_in_app)
        sizer.Add(self.comments_list, 1, wx.EXPAND | wx.ALL, 5)
        sizer.Add(wx.StaticText(page, label='Detalhes do comentário selecionado:'), 0, wx.LEFT | wx.TOP, 5)
        self.comment_details_field = wx.TextCtrl(
            page, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 125)
        )
        self.comment_details_field.SetName('Detalhes do comentário selecionado, somente leitura')
        self.comment_details_field.Bind(wx.EVT_KEY_DOWN, self._keep_tab_in_app)
        sizer.Add(self.comment_details_field, 0, wx.EXPAND | wx.ALL, 5)
        self.reply_button = wx.Button(page, label=REPLY_LABEL)
        self.reply_button.Bind(wx.EVT_BUTTON, self._toggle_reply)
        self.reply_button.Bind(wx.EVT_KEY_DOWN, self._keep_tab_in_app)
        sizer.Add(self.reply_button, 0, wx.ALL, 5)
        sizer.Add(wx.StaticText(page, label=f'Escrever comentário ({write_key}):'), 0, wx.LEFT | wx.TOP, 5)
        self.comment_entry = wx.TextCtrl(page, style=wx.TE_PROCESS_ENTER)
        self.comment_entry.SetName(NEW_COMMENT_NAME)
        set_shortcut(self.comment_entry, shortcut=write_key)
        self.comment_entry.Bind(wx.EVT_KEY_DOWN, self._keep_tab_in_app)
        self.comment_entry.Bind(wx.EVT_TEXT_ENTER, self._publish_comment)
        sizer.Add(self.comment_entry, 0, wx.EXPAND | wx.ALL, 5)
        self._reply_target = None
        self.publish_button = wx.Button(page, label='Publicar comentário')
        self.publish_button.SetName('Publicar comentário')
        self.publish_button.Bind(wx.EVT_BUTTON, self._publish_comment)
        self.publish_button.Bind(wx.EVT_KEY_DOWN, self._keep_tab_in_app)
        sizer.Add(self.publish_button, 0, wx.ALL, 5)
        sizer.Add(wx.StaticText(page, label='Esc volta ao player.'), 0, wx.ALL, 5)
        page.SetSizer(sizer)
        self.activities.AddPage(page, 'Comentários')

    def _render_comments(self):
        data = self.platform_data.get(self._active_name, {})
        comments = data.get('comments', [])
        selected = self._selected_comment()
        selected_id = selected.get('id') if selected else None
        self._comment_items = tuple(sort_comments(
            (comment if isinstance(comment, dict) else {'id': str(index), 'text': str(comment)}
             for index, comment in enumerate(comments, start=1)),
            getattr(self, '_comment_order', 'network'),
        ))
        self.comments_list.Set([
            comment_list_label(index, len(self._comment_items), item.get('text', ''))
            for index, item in enumerate(self._comment_items, start=1)
        ])
        # A reply belongs to one comment; drop it when that comment is no longer listed
        # (ids repeat between videos, so the text must match too).
        target = getattr(self, '_reply_target', None)
        if target and not any(item.get('id') == target['id'] and item.get('text') == target['text']
                              for item in self._comment_items):
            self._set_reply_target(None)
        elif target:
            # Reordering moved it: the field's name must tell its number of now.
            position = next(index for index, item in enumerate(self._comment_items, start=1)
                            if item.get('id') == target['id'] and item.get('text') == target['text'])
            if position != target.get('index'):
                self._set_reply_target({**target, 'index': position})
        # Only the comments screen on view answers for a published comment: a list
        # refreshed elsewhere must not move the focus to it.
        focus_text = data.get('focus_comment_text')
        if focus_text and self.activities.GetSelection() == 1:
            data.pop('focus_comment_text', None)
        else:
            focus_text = None
        self._posted_comment_found = None
        found = find_posted_comment(self._comment_items, focus_text) if focus_text else None
        if focus_text and self._comment_items:
            self._posted_comment_found = found is not None
        if found is not None:
            selected_index = found
        else:
            # Not found: the selection stays where it was, not on someone else's comment.
            selected_index = next(
                (index for index, item in enumerate(self._comment_items) if item.get('id') == selected_id),
                0,
            )
        if self._comment_items:
            self.comments_list.SetSelection(selected_index)
        self._show_selected_comment()
        if focus_text and self._comment_items:
            self.comments_list.SetFocus()

    def _comment_order_changed(self, event=None):
        """Reorder the comments already loaded and say, once, what happened."""
        index = self.comment_order_choice.GetSelection()
        if not 0 <= index < len(COMMENT_ORDERS):
            return
        order = COMMENT_ORDERS[index][1]
        self._comment_order = order
        # The selected comment is kept by _render_comments, wherever it moved to.
        self._render_comments()
        if not self._comment_items:
            self.status('Nenhum comentário carregado para ordenar.')
        elif order_has_data(self._comment_items, order):
            self.status(ORDER_ANNOUNCEMENTS[order])
        else:
            self.status(ORDER_UNAVAILABLE[order])

    def _selected_comment(self):
        index = self.comments_list.GetSelection()
        items = getattr(self, '_comment_items', ())
        return items[index] if 0 <= index < len(items) else None

    def _comment_selected(self, event=None):
        self._show_selected_comment()
        if event:
            event.Skip()

    def _show_selected_comment(self):
        item = self._selected_comment()
        if not item:
            self.comment_details_field.ChangeValue('Nenhum comentário selecionado.')
            self.comment_details_field.SetName('Detalhes do comentário selecionado, somente leitura, nenhum comentário selecionado')
            return
        index = self.comments_list.GetSelection() + 1
        count = len(self._comment_items)
        text = item.get('text', '')
        self.comment_details_field.ChangeValue(
            comment_details_text(index, count, text, item.get('time'), item.get('likes')))
        self.comment_details_field.SetName(f'Detalhes do comentário {index} de {count}, somente leitura')

    def _set_reply_target(self, target):
        """Make the text field answer the given comment, or publish a new one with None."""
        self._reply_target = target
        if target:
            self.reply_button.SetLabel(CANCEL_REPLY_LABEL)
            self.comment_entry.SetName(f"Escrever resposta ao comentário {target['index']}: "
                                       f"{target['text'][:80]}. Enter publica após confirmação")
        else:
            self.reply_button.SetLabel(REPLY_LABEL)
            self.comment_entry.SetName(NEW_COMMENT_NAME)

    def _toggle_reply(self, event=None):
        if self._reply_target:
            self._set_reply_target(None)
            self.status('Resposta cancelada. O campo volta a publicar um comentário novo.')
            self.comment_entry.SetFocus()
            return
        self._reply_to_selected()

    def _reply_to_selected(self):
        """Answer the comment selected in the list (the reply button and Ctrl+R on the list)."""
        item = self._selected_comment()
        if not item:
            self.status('Escolha um comentário na lista antes de responder.')
            self.comments_list.SetFocus()
            return
        index = self.comments_list.GetSelection() + 1
        text = item.get('text', '')
        self._set_reply_target({'id': item.get('id'), 'text': text, 'index': index})
        self.status(f'Respondendo ao comentário {index}: {text[:80]}. '
                    'Escreva a resposta e pressione Enter para publicar.')
        self.comment_entry.SetFocus()

    def write_comment(self):
        """Alt+V: write a new comment on the current video, opening its comments if needed."""
        if self._reply_target:
            self._set_reply_target(None)
        if self.activities.GetSelection() == 1:
            self.comment_entry.SetFocus()
            self.status('Escreva o comentário para o vídeo atual e pressione Enter para publicar.')
            return
        client = self.clients.get(self._active_name)
        if client and client.pending:
            self.status('Aguarde o comando anterior terminar antes de escrever um comentário.')
            return
        if self.current():
            self.platform_data.setdefault(self._active_name, {})['focus_comment_entry'] = True
        self.dispatch('open_comments')

    def _publish_comment(self, event=None):
        name = self._active_name
        try:
            text = prepare_comment(self.comment_entry.GetValue(), name)
        except ValueError as error:
            self.status(str(error))
            self.comment_entry.SetFocus()
            return
        client = self.clients.get(name)
        if not client or client.pending:
            self.status('Aguarde o comando anterior terminar antes de publicar.')
            return
        target = self._reply_target
        argument = {'text': text}
        if target:
            argument.update(replyTo=target['id'], replyText=target['text'])
            question = (f"Responder ao comentário {target['index']} no {name}?\n\n"
                        f"Comentário: {target['text']}\n\nResposta: {text}")
        else:
            question = f'Publicar este comentário no {name}?\n\n{text}'
        answer = wx.MessageBox(question, 'Confirmar publicação', wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, self)
        if answer != wx.YES:
            self.comment_entry.SetFocus()
            return
        # Focus stays on the text so it returns there when the page answers.
        self.comment_entry.SetFocus()
        self.publish_button.Disable()
        self.status('Publicando resposta...' if target else 'Publicando comentário...')
        self.dispatch('post_comment', argument)

    def _build_search(self):
        page = wx.Panel(self.activities)
        sizer = wx.BoxSizer(wx.VERTICAL)
        # The tab whose videos this screen is listing; None while it is the search.
        self._list_kind = self._list_platform = None
        self.query_label = wx.StaticText(page, label='Pesquisar vídeos:')
        sizer.Add(self.query_label, 0, wx.ALL, 5)
        self.query_field = wx.TextCtrl(page, style=wx.TE_PROCESS_ENTER)
        self.query_field.SetName('Termo da pesquisa')
        self.query_field.Bind(wx.EVT_TEXT_ENTER, self.search)
        self.query_field.Bind(wx.EVT_KEY_DOWN, self._query_key_down)
        sizer.Add(self.query_field, 0, wx.EXPAND | wx.ALL, 5)
        self.search_progress_label = wx.StaticText(page, label='Pesquisa em andamento...')
        self.search_progress_label.SetName('Pesquisa em andamento')
        sizer.Add(self.search_progress_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.search_progress = wx.Gauge(page, range=100, style=wx.GA_HORIZONTAL)
        self.search_progress.SetName('Progresso da pesquisa, em andamento')
        sizer.Add(self.search_progress, 0, wx.EXPAND | wx.ALL, 5)
        self.search_progress_label.Hide()
        self.search_progress.Hide()
        self.results_list = wx.ListBox(page)
        self.results_list.SetName('Resultados da pesquisa')
        self.results_list.Bind(wx.EVT_LISTBOX_DCLICK, self.open_result)
        self.results_list.Bind(wx.EVT_LISTBOX, self._result_selected)
        self.results_list.Bind(wx.EVT_KEY_DOWN, self._results_key_down)
        sizer.Add(self.results_list, 1, wx.EXPAND | wx.ALL, 5)
        self.list_help = wx.StaticText(page, label=SEARCH_HELP)
        sizer.Add(self.list_help, 0, wx.ALL, 5)
        self.load_more_button = wx.Button(page, label='Carregar mais resultados')
        self.load_more_button.SetName('Carregar mais resultados da pesquisa')
        self.load_more_button.Bind(wx.EVT_BUTTON, self.load_more_results)
        self.load_more_button.Bind(wx.EVT_KEY_DOWN, self._keep_tab_in_app)
        self.load_more_button.Disable()
        sizer.Add(self.load_more_button, 0, wx.ALL, 5)
        self.feed_button = wx.Button(page, label='Voltar ao feed')
        self.feed_button.Bind(wx.EVT_BUTTON, self.home)
        self.feed_button.Bind(wx.EVT_KEY_DOWN, self._keep_tab_in_app)
        sizer.Add(self.feed_button, 0, wx.ALL, 5)
        page.SetSizer(sizer)
        self.activities.AddPage(page, 'Pesquisa')

    def _build_live_chat(self):
        page = wx.Panel(self.activities)
        sizer = wx.BoxSizer(wx.VERTICAL)
        self.live_chat_hint = wx.StaticText(
            page,
            label='Chat da live em tempo real (Use as setas para rolar pelas mensagens; Esc ou Alt+Shift+T fecha o chat):'
        )
        self.live_chat_hint.SetName('Instruções do chat da live')
        sizer.Add(self.live_chat_hint, 0, wx.ALL, 5)

        self.live_chat_list = wx.ListBox(page, style=wx.LB_SINGLE)
        self.live_chat_list.SetName('Mensagens do chat da live. Use as setas para rolar pelas mensagens; Esc ou Alt+Shift+T fecha o chat.')
        self.live_chat_list.Bind(wx.EVT_LISTBOX, self._live_chat_selected)
        self.live_chat_list.Bind(wx.EVT_KEY_DOWN, self._live_chat_key_down)
        sizer.Add(self.live_chat_list, 1, wx.EXPAND | wx.ALL, 5)

        sizer.Add(wx.StaticText(page, label='Detalhes da mensagem selecionada:'), 0, wx.LEFT | wx.TOP, 5)
        self.live_chat_details_field = wx.TextCtrl(
            page, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 100)
        )
        self.live_chat_details_field.SetName('Detalhes da mensagem selecionada no chat da live, somente leitura')
        self.live_chat_details_field.Bind(wx.EVT_KEY_DOWN, self._live_chat_key_down)
        sizer.Add(self.live_chat_details_field, 0, wx.EXPAND | wx.ALL, 5)

        self.close_live_chat_button = wx.Button(page, label='Fechar chat da live')
        self.close_live_chat_button.SetName('Fechar chat da live')
        self.close_live_chat_button.Bind(wx.EVT_BUTTON, lambda e: self._close_live_chat(notify=True))
        self.close_live_chat_button.Bind(wx.EVT_KEY_DOWN, self._live_chat_key_down)
        sizer.Add(self.close_live_chat_button, 0, wx.ALL, 5)

        page.SetSizer(sizer)
        self.activities.AddPage(page, 'Chat da Live')
        self._live_chat_messages = []

    def _live_chat_selected(self, event=None):
        if not hasattr(self, 'live_chat_list') or not hasattr(self, '_live_chat_messages'):
            return
        index = self.live_chat_list.GetSelection()
        if 0 <= index < len(self._live_chat_messages):
            msg = self._live_chat_messages[index]
            total = len(self._live_chat_messages)
            self.live_chat_details_field.ChangeValue(msg)
            self.live_chat_details_field.SetName(f'Detalhes da mensagem {index + 1} de {total}, somente leitura')
            focused = wx.Window.FindFocus() if wx.GetApp() else None
            if focused != getattr(self, 'live_chat_list', None):
                if not speak_with_accessible_output(msg, interrupt=False) and not speak_with_nvda(msg):
                    raise_uia_notification(self.status_field, msg)
        if event:
            event.Skip()

    def _live_chat_key_down(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self._close_live_chat(notify=True)
            return
        if event.GetKeyCode() == wx.WXK_TAB and not event.ControlDown() and not event.AltDown():
            self._keep_tab_in_app(event)
            return
        event.Skip()

    def _open_live_chat(self):
        if self._active_name != 'TikTok':
            self.status('O chat ao vivo está disponível apenas em transmissões do TikTok.')
            return
        client = self.clients.get('TikTok')
        if not client or not client.active:
            self.status('Abra o TikTok antes de ler o chat.')
            return
        self.status('Abrindo chat da live...')
        client.execute('toggle_live_chat', {'force_start': True}, lambda result: self._on_live_chat_toggled(result))

    def _close_live_chat(self, notify=True):
        self._live_chat_open = False
        client = self.clients.get('TikTok')
        if client and client.active:
            client.execute('toggle_live_chat', {'force_stop': True}, lambda res: None)
        if hasattr(self, 'activities') and self.activities.GetSelection() == 3:
            if self._show_player_page():
                self.player_focus_target.SetFocus()
        if notify:
            self.status('Chat da live fechado e leitura desativada.')

    def _configure_accelerators(self):
        entries = []
        for action, modifiers, key in accelerator_specs(getattr(self, 'shortcuts', None)):
            identifier = wx.NewIdRef()
            self._accelerator_ids[action] = identifier
            self.Bind(wx.EVT_MENU, lambda e, a=action: MainFrame._invoke_shortcut(self, a), id=identifier)
            entries.append((modifiers, key, identifier))
        self.SetAcceleratorTable(wx.AcceleratorTable(entries))

    def _invoke_shortcut(self, action):
        if action == 'show_help': self.show_keyboard_help(); return
        if action == 'toggle_page_controls': self.toggle_page_controls(); return
        if action == 'toggle_interface': self.toggle_interface(); return
        # Also with the interface hidden, where no Voltar is on screen.
        if action == 'back_to_start_menu': self.back_to_start_menu(); return
        if action.startswith('select_'):
            self._open_platform({'select_tiktok': 'TikTok', 'select_instagram': 'Instagram', 'select_youtube': 'YouTube', 'select_kwai': 'Kwai'}[action]); return
        if action == 'open_link': self.open_link(); return
        if action == 'download_video': self.start_video_download(); return
        if action == 'download_audio': self.start_audio_download(); return
        if action == 'download_list': self.start_list_download(); return
        if action == 'open_liked': self.open_library('liked'); return
        if action == 'open_favorites': self.open_library('favorites'); return
        if action == 'return_results': self.return_to_results(); return
        if action in ('focus_first', 'focus_last'): self.focus_interface_edge(action == 'focus_last'); return
        self.dispatch(MEDIA_ACTIONS.get(action, action))

    def _feed_shortcut(self):
        """The active platform's own key: pressed with it open, it reloads the feed."""
        action = {'TikTok': 'select_tiktok', 'Instagram': 'select_instagram',
                  'YouTube': 'select_youtube', 'Kwai': 'select_kwai'}.get(self._active_name, 'select_tiktok')
        return action_shortcut(action, self.shortcuts)

    def focus_interface_edge(self, last=False):
        """Ctrl+Home and Ctrl+End as in a browser: the first or the last control of the screen.

        Inside a text field they keep their usual meaning, start and end of the text.
        """
        focused = wx.Window.FindFocus()
        if focused is not None and focused is self.current():
            return
        if isinstance(focused, wx.TextCtrl):
            if last:
                focused.SetInsertionPointEnd()
            else:
                focused.SetInsertionPoint(0)
            focused.ShowPosition(focused.GetInsertionPoint())
            return
        page = self.activities.GetSelection()
        if page == 0:
            controls = self._player_controls()
        elif page == 1:
            controls = self._comment_focus_controls()
        elif page == 2:
            controls = self._search_controls()
        elif page == 3:
            controls = (self.live_chat_list, self.live_chat_details_field,
                        getattr(self, 'close_live_chat_button', None))
        elif page == self.start_menu_page:
            # One control only: the edge is the first or the last item of the list.
            count = self.start_menu.GetCount()
            if count:
                self.start_menu.SetSelection(count - 1 if last else 0)
            self.start_menu.SetFocus()
            return
        else:
            return
        controls = [c for c in controls if c is not None and c.IsShown() and c.IsEnabled()]
        if controls:
            controls[-1 if last else 0].SetFocus()

    def _on_system_hotkey(self, event):
        action = next((name for name, identifier in self._system_hotkey_ids.items()
                       if int(identifier) == event.GetId()), None)
        if action:
            logger.info('Global shortcut received: action=%s active=%s', action, self.IsActive())
            self._invoke_shortcut(action)

    def _activation_changed(self, event):
        active = event.GetActive()
        self._sync_system_hotkeys(active)
        self._actions_menu_activation(active)
        if active:
            self._restore_offscreen_position()
            # The embedded page can be suspended by the browser engine while
            # the window is unfocused/occluded, and any DOM changes it made
            # in that state (the feed swapping in a new <video> element) can
            # be missed by the MutationObserver below, which is suspended
            # right along with it. Re-sweep for the video that's live now
            # instead of leaving auto-scroll stuck until the user manually
            # retoggles it.
            self._start_dynamic_timer()
        event.Skip()

    def _on_iconize(self, event):
        # WebView2 is a child window and does not reliably get notified
        # when the top-level window is minimized/restored (a documented
        # WebView2 limitation), which left it unable to reliably process
        # commands -- including next/previous, and by extension auto-scroll
        # -- until the window was brought back. Alt+Tab-ing to another
        # window (which only covers this one, never truly minimizing it)
        # doesn't hit this; only a real minimize (the taskbar button, or
        # Windows+D) does.
        #
        # Intercept the real minimize and move the window off-screen
        # instead: from Windows' and WebView2's perspective it stays a
        # normal, restored (never iconized) window, so nothing suspends
        # its renderer, while the user sees the same result -- the window
        # is gone from view, and its taskbar button brings it back.
        # Configurable (Configurações > Janela): some users may prefer a
        # real, OS-standard minimize over this trade-off.
        if event.IsIconized() and self.avoid_real_minimize:
            wx.CallAfter(self._replace_minimize_with_offscreen)
        event.Skip()

    def _load_window_settings(self):
        from video_download import load_download_settings
        settings = load_download_settings()
        self.avoid_real_minimize = settings.get('avoid_real_minimize', True)
        self.interface_hidden = settings.get('interface_hidden', False) is True

    def _replace_minimize_with_offscreen(self):
        if self._closing_app or not self.IsIconized():
            return
        if self._restore_position is None:
            pos = self.GetPosition()
            # BUG-10: Nunca salva uma posição que já está fora da tela como
            # ponto de restauração. Coordenadas válidas são maiores que -8192
            # (limite conservador para multi-monitor com monitores à esquerda)
            # e menores que 32000 (limite razoável para qualquer configuração).
            if pos.x > -8192 and pos.y > -8192 and pos.x < 32000 and pos.y < 32000:
                self._restore_position = pos
            else:
                # Posição parece inválida: usar centro do monitor principal.
                display = wx.Display(0)
                rect = display.GetClientArea()
                self._restore_position = wx.Point(
                    rect.x + rect.width // 4,
                    rect.y + rect.height // 4,
                )
        position = self._restore_position
        # Undo the minimize without activating: Windows already moved on to the
        # next window, and an activation here would restore the position at once
        # and forget it, leaving the window lost off-screen.
        ctypes.windll.user32.ShowWindow(wintypes.HWND(self.GetHandle()), SW_SHOWNOACTIVATE)
        self._restore_position = position
        self.SetPosition(wx.Point(-32000, -32000))

    def _restore_offscreen_position(self):
        if self._restore_position is not None:
            self.SetPosition(self._restore_position)
            self._restore_position = None

    def _sync_system_hotkeys(self, active):
        actions = set(self.global_shortcuts)
        if active and 'toggle_page_controls' not in actions:
            actions.add('toggle_page_controls')
        # Global registrations must survive activation changes. Unregistering
        # and registering every time the window minimizes creates a small but
        # real gap in which Windows sends Alt+Down nowhere.
        for action in self._registered_hotkey_actions - actions:
            identifier = self._system_hotkey_ids[action]
            self.UnregisterHotKey(identifier)
            self._registered_hotkeys.discard(identifier)
        self._registered_hotkey_actions.intersection_update(actions)
        for action in actions - self._registered_hotkey_actions:
            identifier = self._system_hotkey_ids.setdefault(action, int(wx.NewIdRef()))
            modifiers, key = shortcut_to_windows(self.shortcuts[action])
            if self.RegisterHotKey(identifier, modifiers, key):
                self._registered_hotkeys.add(identifier)
                self._registered_hotkey_actions.add(action)
            else:
                self.status(f'Não foi possível ativar o atalho global {action_shortcut(action, self.shortcuts)}; ele pode estar em uso por outro programa.')

    def _release_hotkey(self):
        """Release every Windows registration once, only on close or reconfigure."""
        for identifier in tuple(self._registered_hotkeys):
            self.UnregisterHotKey(identifier)
        self._registered_hotkeys.clear()
        self._registered_hotkey_actions.clear()

    def show_keyboard_help(self, event=None):
        dialog = wx.Dialog(self, title='Ajuda rápida de atalhos', style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        dialog.SetMinSize((520, 380))
        root = wx.BoxSizer(wx.VERTICAL)
        label = wx.StaticText(dialog, label='Ajuda rápida de atalhos')
        field = wx.TextCtrl(dialog, value=keyboard_help_text(self.shortcuts), style=wx.TE_MULTILINE | wx.TE_READONLY)
        field.SetName('Ajuda rápida de atalhos')
        close = wx.Button(dialog, wx.ID_OK, 'Fechar')
        root.Add(label, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 10)
        root.Add(field, 1, wx.EXPAND | wx.ALL, 10)
        root.Add(close, 0, wx.ALIGN_RIGHT | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        dialog.SetSizerAndFit(root)
        dialog.SetSize((560, 500))
        field.SetFocus()
        dialog.ShowModal()
        dialog.Destroy()

    def _show_new_release_notes_if_needed(self):
        if self.IsBeingDeleted():
            return
        if not has_seen_current_release():
            self.show_release_notes()
        self._tell_moved_shortcuts()

    def _tell_moved_shortcuts(self):
        """Say once which new commands gave their default key up to the person's own choice."""
        moved = moved_shortcuts()
        if not moved:
            return
        lines = '\n'.join(f'{label}: {display_shortcut(key)}' for label, key in moved)
        wx.MessageBox('Seus atalhos personalizados foram mantidos. Como o atalho padrão destes comandos '
                      f'já estava em uso, eles receberam outro:\n\n{lines}\n\n'
                      'Você pode trocar nas Configurações.',
                      'Atalhos alterados', wx.OK | wx.ICON_INFORMATION, self)
        try:
            # Saved, the keys no longer collide and the notice does not come back.
            save_shortcut_settings(*load_shortcut_settings())
        except (OSError, ValueError):
            logger.exception('Could not save the shortcuts that were moved')

    def show_release_notes(self, event=None):
        try:
            text = load_release_history()
        except (OSError, UnicodeError) as error:
            wx.MessageBox(f'Não foi possível abrir as novidades desta versão.\n\n{error}',
                          'Novidades', wx.OK | wx.ICON_ERROR, self)
            return
        dialog = ReleaseNotesDialog(self, text)
        try:
            dialog.ShowModal()
        finally:
            dialog.Destroy()
        try:
            mark_current_release_seen()
        except OSError as error:
            self.status(f'Não foi possível registrar a leitura das novidades: {error}')

    def _refresh_session_controls(self):
        name = self.network.GetStringSelection()
        self.platform_field.SetLabel(f'Plataforma ativa: {name}. Ctrl+1 abre TikTok; Ctrl+2 abre Instagram; Ctrl+3 abre YouTube; Ctrl+4 abre Kwai; F10 menus.')
        self._refresh_start_menu()

    def _plain_shortcuts(self, event):
        if self.activities.GetSelection() == getattr(self, 'hidden_page', -1):
            # The hidden interface comes back only through its shortcut. Tab and
            # Esc stay here, or the focus would land on the page or on a control;
            # only a video opened from a list goes back to it with Esc.
            if event.GetKeyCode() in (wx.WXK_TAB, wx.WXK_ESCAPE) and not event.AltDown() and not event.ControlDown():
                if event.GetKeyCode() == wx.WXK_ESCAPE:
                    self._leave_hidden_list_video()
                return
            event.Skip()
            return
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            # With no platform open there is no feed or player to go back to:
            # the start menu is the way out, or it would be lost for good.
            if self.current() is None and self.activities.GetSelection() != self.start_menu_page:
                if self.activities.GetSelection() == 2:
                    self._set_search_loading(False)
                play_sound('voltar')
                self._show_start_menu()
                return
            if self.activities.GetSelection() == 2:
                self._set_search_loading(False)
                play_sound('voltar')
                self.home()
                return
            elif self.activities.GetSelection() == 3:
                play_sound('voltar')
                self._close_live_chat(notify=True)
                return
            elif self.activities.GetSelection() not in (0, self.start_menu_page):
                play_sound('voltar')
                self.focus_controls()
                return
        focused = wx.Window.FindFocus()
        if (event.GetKeyCode() == wx.WXK_ESCAPE and not event.HasAnyModifiers()
                and self._leave_list_video(focused) is True):
            return
        if self._player_key(event, focused) is True or self._search_key(event, focused) is True:
            return
        if event.GetKeyCode() == wx.WXK_TAB and not event.ControlDown() and not event.AltDown():
            if self.activities.GetSelection() == 1:
                self._cycle_comment_focus(focused, event.ShiftDown())
                return
            elif self.activities.GetSelection() == 2:
                controls = self._search_controls()
                try:
                    index = controls.index(focused)
                except ValueError:
                    if controls and controls[0].IsEnabled():
                        controls[0].SetFocus()
                    return
                offset = -1 if event.ShiftDown() else 1
                for i in range(1, len(controls) + 1):
                    next_idx = (index + offset * i) % len(controls)
                    if controls[next_idx].IsEnabled() and controls[next_idx].IsShown():
                        controls[next_idx].SetFocus()
                        break
                return
            elif self.activities.GetSelection() == 3:
                controls = (self.live_chat_list, self.live_chat_details_field, getattr(self, 'close_live_chat_button', None))
                controls = tuple(c for c in controls if c is not None)
                try:
                    index = controls.index(focused)
                except ValueError:
                    if controls and controls[0].IsEnabled():
                        controls[0].SetFocus()
                    return
                offset = -1 if event.ShiftDown() else 1
                for i in range(1, len(controls) + 1):
                    next_idx = (index + offset * i) % len(controls)
                    if controls[next_idx].IsEnabled() and controls[next_idx].IsShown():
                        controls[next_idx].SetFocus()
                        break
                return

        if focused is getattr(self, 'results_list', None) and event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not event.HasAnyModifiers():
            self.open_result()
            return
        # Same guarantee the results list has: Enter reaches the menu even if the
        # panel's own navigation would take the key first.
        if focused is getattr(self, 'start_menu', None) and event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not event.HasAnyModifiers():
            self._activate_start_menu_item()
            return
        if (event.HasAnyModifiers() or isinstance(focused, wx.TextCtrl) and focused.IsEditable()
                or focused is self.current()):
            event.Skip()
            return
        event.Skip()

    def _keep_tab_in_app(self, event):
        if (event.GetKeyCode() != wx.WXK_TAB or event.ControlDown() or event.AltDown()):
            event.Skip()
            return
        if self.activities.GetSelection() == 1:
            self._cycle_comment_focus(event.GetEventObject(), event.ShiftDown())
            return
        controls = (
            (),  # the Player handles Tab itself, in _player_key
            (),
            self._search_controls(),
            (self.live_chat_list, self.live_chat_details_field, getattr(self, 'close_live_chat_button', None)),
            (getattr(self, 'start_menu', None),),
            (),
        )[self.activities.GetSelection()]
        
        # Filtra caso a aba ainda esteja sendo montada; controles ocultos saem da ordem.
        controls = tuple(c for c in controls if c is not None and c.IsShown())
        
        source = event.GetEventObject()
        try:
            index = controls.index(source)
        except ValueError:
            event.Skip()
            return
        offset = -1 if event.ShiftDown() else 1
        controls[(index + offset) % len(controls)].SetFocus()

    def _comment_focus_controls(self):
        controls = (getattr(self, 'comment_order_choice', None), self.comments_list, self.comment_details_field,
                    getattr(self, 'reply_button', None), getattr(self, 'comment_entry', None),
                    getattr(self, 'publish_button', None))
        return tuple(control for control in controls if control is not None)

    def _cycle_comment_focus(self, source, backwards=False):
        controls = self._comment_focus_controls()
        try:
            index = controls.index(source)
        except ValueError:
            controls[-1 if backwards else 0].SetFocus()
            return
        offset = -1 if backwards else 1
        # Publicar is disabled while a comment is being sent; skip it.
        for step in range(1, len(controls) + 1):
            control = controls[(index + offset * step) % len(controls)]
            if control.IsEnabled():
                control.SetFocus()
                return

    def _query_key_down(self, event):
        if event.GetKeyCode() == wx.WXK_DOWN and not event.HasAnyModifiers() and self._results \
                and self.results_list.IsShown():
            if self.results_list.GetSelection() == wx.NOT_FOUND:
                self.results_list.SetSelection(0)
            self.platform_data[self._active_name]['result_index'] = self.results_list.GetSelection()
            self.results_list.SetFocus()
            return
        self._keep_tab_in_app(event)

    def _results_key_down(self, event):
        if event.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not event.HasAnyModifiers():
            self.open_result()
            return
        self._keep_tab_in_app(event)

    def _result_selected(self, event):
        play_sound('navegar')
        index = self.results_list.GetSelection()
        data = self.platform_data[self._active_name]
        data['result_index'] = index
        if data.get('library'):
            # Kept per list, so a tab shown again opens where the person was.
            data.setdefault('library_positions', {})[data['library']] = index
        if getattr(self, '_results', None) and 0 <= index < len(self._results):
            item = self._results[index]
            self.status(f"{item.author}: {item.description}")

    def status(self, message, interrupt=True):
        """Show and speak a message; without interrupt, after what the reader is saying."""
        if self._closing_app:
            return
        message = str(message)[:3000]
        self.SetStatusText(message)
        self.status_field.SetLabel(message[:240])
        self.status_field.Wrap(max(400, self.panel.GetClientSize().width - 20))
        if not speak_with_accessible_output(message, interrupt) and not speak_with_nvda(message):
            raise_uia_notification(self.status_field, message)
        self.panel.Layout()

    def current(self):
        return self.views.get(self.network.GetStringSelection())

    def _tiktok_follow_verification_active(self):
        return bool(self.platform_data.get('TikTok', {}).get('follow_verification'))

    def focus_controls(self, event=None):
        if getattr(self, '_live_chat_open', False):
            self._close_live_chat(notify=False)
        if self._show_player_page():
            super().focus_controls(event)
            return
        # Hidden interface: F6 and the other ways back land on the empty page.
        self._pending_page_focus = None
        view = self.current()
        if view is not None:
            view.SetCanFocus(False)

    def select_network(self, event=None):
        name = self.network.GetStringSelection()
        old = self.clients.get(self._active_name)
        if old and old.pending:
            self.network.SetStringSelection(self._active_name)
            self.status('Aguarde a conclusão da ação antes de trocar de rede.')
            return
        # BUG-11: Desativa a rolagem automática ao trocar de rede para evitar
        # que scripts de monitoramento continuem injetando em páginas de outra
        # plataforma que pode ter estrutura HTML diferente ou estar em login.
        if getattr(self, 'auto_scroll_enabled', False):
            self.auto_scroll_enabled = False
            self.status('Rolagem automática desativada ao trocar de rede.')
        if getattr(self, '_live_chat_open', False):
            self._close_live_chat(notify=False)
        self._pending_page_focus = None
        self._active_name = name
        for platform, view in self.views.items():
            self.clients[platform].set_active(platform == name)
            view.Show(platform == name)
        self.hint.Show(self.current() is None)
        self._restore_fields()
        if self.current() is not None:
            self._leave_start_menu()
            self._leave_other_platform_list()
        self._refresh_session_controls()
        self.panel.Layout()
        self.status(f'{name} selecionado. Use Ctrl+1 para TikTok, Ctrl+2 para Instagram, Ctrl+3 para YouTube ou Ctrl+4 para Kwai.' if not self.current()
                    else f'{name} aberto. {self._player_hint("Use os controles ou F6 para entrar na página.")}')

    def _player_hint(self, usual):
        """What to do next with a platform open: with the interface hidden there
        are no controls to use, so the way back to them is said instead."""
        return self._hidden_interface_hint() if getattr(self, 'interface_hidden', False) else usual

    def open_network(self, event=None, *, url=None, after_load=None, quiet=False):
        if self._closing_app:
            return
        name = self.network.GetStringSelection()
        old = self.clients.get(self._active_name)
        if old and old.pending and name != self._active_name:
            self.network.SetStringSelection(self._active_name)
            self.status('Aguarde a conclusão da ação antes de trocar de rede.')
            return
        if not html2.WebView.IsBackendAvailable(html2.WebViewBackendEdge):
            logger.error('WebView2 backend unavailable: wx=%s folder=%s', wx.version(), os.environ.get('WEBVIEW2_BROWSER_EXECUTABLE_FOLDER'))
            self.status('Não foi possível carregar o runtime. Consulte Alt+J, Verificar runtime incluído.')
            return
        logger.info('WebView2 backend ready: version=%s folder=%s',
                    backend_version(),
                    os.environ.get('WEBVIEW2_BROWSER_EXECUTABLE_FOLDER', 'system'))
        self._pending_page_focus = None
        self._active_name = name
        for platform, view in self.views.items():
            self.clients[platform].set_active(platform == name)
            view.Hide()
        self.hint.Hide()
        created = name not in self.views
        if name not in self.views:
            view = html2.WebView.New(backend=html2.WebViewBackendEdge)
            self.views[name] = view
            self.platform_data[name] = {}
            client = WebViewClient(view, name, lambda n=name: self.loaded(n), lambda message, n=name: self._platform_error(n, message),
                                   quiet=quiet)
            client.on_live_chat = self._on_live_chat_incoming
            client.on_notice = lambda message, n=name: self.status(message) if n == self._active_name else None
            if url:
                client.target_url = url
                client.after_load = after_load
            self.clients[name] = client
            view.Bind(html2.EVT_WEBVIEW_NEWWINDOW, self.new_window)
            view.Bind(EVT_WEBVIEW_NEWWINDOW_FEATURES, self.new_window_features)
            view.Bind(html2.EVT_WEBVIEW_LOADED, self._page_document_loaded)
            if not view.Create(self.panel):
                logger.error('WebView2 Create failed: platform=%s', name)
                self.status('Não foi possível criar a página incorporada.')
                client.close()
                del self.views[name], self.clients[name], self.platform_data[name]
                return
            view.SetCanFocus(False)
            client.initialize()
            self.content.Add(view, 1, wx.EXPAND)
        elif url:
            self.clients[name].navigate(url, after_load, quiet=quiet)
        if url or created:
            self._reset_player_video(name)
        self.current().Show()
        self._restore_fields()
        self._leave_start_menu()
        self._leave_other_platform_list()
        self._refresh_session_controls()
        self.panel.Layout()
        if not quiet:
            # Opened to list videos: the caller says what is being loaded instead.
            self.status(f'{name} na janela do aplicativo. '
                        f'{self._player_hint("Use os controles ou F6 para acessar a página.")}')

    def _close_platforms(self):
        """Close every platform page, leaving the app as before any was opened.

        False while a download still reads from a page, or a comment is being
        published: closing it would drop the answer, and the person would not
        know whether the comment was posted.
        """
        transfer = getattr(self, '_browser_download', None)
        if transfer is not None and not transfer.done:
            self.status('Aguarde o download terminar.')
            return False
        # Both have a time limit in the client, so the wait always ends.
        waiting = {client.pending['action'] for client in self.clients.values() if client.pending}
        if 'download_link' in waiting:
            self.status('Aguarde o aplicativo identificar o vídeo do download.')
            return False
        if 'post_comment' in waiting:
            self.status('Aguarde a confirmação do comentário antes de voltar ao menu inicial.')
            return False
        if getattr(self, '_live_chat_open', False):
            self._close_live_chat(notify=False)
        self._cancel_library()
        self._set_search_loading(False)
        context = self.platform_data.get('TikTok', {}).pop('follow_verification', None)
        if context and context.get('worker'):
            context['worker'].close()
        self.auto_scroll_enabled = False
        self._pending_page_focus = None
        for name, view in tuple(self.views.items()):
            # A command still running is dropped with its page: no answer comes back.
            self.clients.pop(name).close()
            self.content.Detach(view)
            view.Destroy()
        self.views.clear()
        self.platform_data.clear()
        self.hint.Show()
        self._restore_fields()
        self._refresh_session_controls()
        self.panel.Layout()
        return True

    def open_link(self, event=None):
        with wx.TextEntryDialog(self, 'Cole a URL de um vídeo do TikTok, Reel do Instagram ou Short do YouTube:',
                                'Abrir link a partir de uma URL') as dialog:
            dialog.FindWindow(wx.ID_OK).SetLabel('Abrir vídeo')
            dialog.Bind(wx.EVT_BUTTON, self._confirm_video_link, id=wx.ID_OK)
            if dialog.ShowModal() != wx.ID_OK:
                return
            self.open_video_link(dialog.GetValue())

    def _confirm_video_link(self, event):
        # Checked while the dialog is still open: closed, the focus returning
        # to the window would cut the error off, and the text would be lost.
        dialog = event.GetEventObject().GetTopLevelParent()
        # GetValue() keeps the text the dialog had when it opened until OK finishes:
        # read here, every link was empty and "invalid". This copies the field first.
        dialog.TransferDataFromWindow()
        try:
            parse_video_link(dialog.GetValue())
        except VideoControlError as error:
            self.status(str(error))
            return
        event.Skip()

    def open_video_link(self, value):
        try:
            name, url = parse_video_link(value)
        except VideoControlError as error:
            self.status(str(error))
            return
        if any(client.pending for client in self.clients.values()):
            self.status('Aguarde o comando anterior.')
            return
        self._stop_unopened_library()
        if getattr(self, '_live_chat_open', False):
            self._close_live_chat(notify=False)
        self.network.SetStringSelection(name)
        if isinstance(self.platform_data, dict) and name in self.platform_data:
            self.platform_data[name]['is_list_mode'] = False
        self.open_network(url=url, after_load=lambda: self.dispatch('play')
                          if self._active_name == name and not self._closing_app else None)
        self.focus_controls()

    def _restore_fields(self):
        data = self.platform_data.get(self._active_name, {})
        self._render_player()
        self._render_comments()
        results = data.get('results', ())
        if results != self._results:
            self._results = results
            self.results_list.Set([item.label for item in self._results])
        self._name_results(data.get('library') or ('profile' if data.get('profile_list') else
                                                   None if results else data.get('player_tab')))
        if self._results:
            self.results_list.SetSelection(max(0, min(data.get('result_index', 0), len(self._results) - 1)))
        load_more = getattr(self, 'load_more_button', None)
        if load_more:
            load_more.Enable(bool(results and data.get('search_url')))

    def _platform_error(self, platform, message):
        logger.warning('Platform error: platform=%s message=%s', platform, message)
        data = self.platform_data.get(platform, {})
        # A refresh that failed must not leave a published comment to be announced
        # later, nor to pull the focus into a list drawn for another command.
        data.pop('comment_posted', None)
        data.pop('focus_comment_text', None)
        if not data.get('results'):
            # A profile that never listed anything is not the list on screen.
            data.pop('profile_list', None)
        self._set_search_loading(False)
        self._player_load_failed(platform)
        if platform == self._active_name:
            self.status(message)

    def loaded(self, platform):
        if platform != self._active_name or self._closing_app:
            return
        if not self.clients[platform].active:
            return
        if self._pending_page_focus is self.current():
            wx.CallAfter(self._enter_page, self.current())
        elif not (self.clients[platform].after_load and (
                getattr(self, '_search_loading', False) is True
                or self.platform_data.get(platform, {}).get('is_list_mode') is True)):
            # A search has just said it is running, and will say when it is done. A video
            # opened from a list or a search was announced, and its playback will be too.
            self.status(f'{platform} carregado. F6 alterna entre a página e os controles.')
        # The page bridge is ready at this point. Refreshing here, rather than
        # waiting for F5, populates details on the first video that is opened.
        # Search collection and explicit playback own the next command. Starting
        # refresh_info here would make dispatch silently discard that command.
        if not self.clients[platform].after_load:
            self.dispatch('refresh_info')

    def _tab_news(self, message):
        """Said after the name of the tab just reached, not over it."""
        self.status(message, interrupt=not self.player_tabs.HasFocus())

    def home(self, event=None, keep_focus=False):
        """Back to the feed; from the tabs, the focus stays on them."""
        if not self.current():
            self.status('Use Ctrl+1 para abrir TikTok, Ctrl+2 para Instagram, Ctrl+3 para YouTube ou Ctrl+4 para Kwai.')
        else:
            if getattr(self, '_live_chat_open', False):
                self._close_live_chat(notify=False)
            self.platform_data[self._active_name]['is_list_mode'] = False
            self.platform_data[self._active_name].pop('player_tab', None)
            self._stop_unopened_library()
            self.clients[self._active_name].set_active(True)
            self.clients[self._active_name].navigate(PLATFORM_URLS[self._active_name])
            self._reset_player_video(self._active_name)
            if keep_focus and self._show_player_page():
                self._tab_news('Voltando ao feed do ' + self._active_name + '...')
                return
            self.focus_controls()
            self.status('Voltando ao feed do ' + self._active_name + '...')

    def return_to_results(self, event=None):
        # On a comment of the list, Ctrl+R answers that comment instead.
        if self.activities.GetSelection() == 1 and wx.Window.FindFocus() is self.comments_list:
            self._reply_to_selected()
            return
        if not self.platform_data.get(self._active_name, {}).get('results'):
            self._focus_query()
            self.status('Faça uma pesquisa para carregar a lista de resultados.')
            return
        client = self.clients[self._active_name]
        if client.pending:
            self.status(f'Aguarde o comando anterior ou use {self._feed_shortcut()} para voltar ao feed.')
            return
        client.set_active(False)
        self._pending_page_focus = None
        self.current().SetCanFocus(False)
        data = self.platform_data[self._active_name]
        kind = data.get('library')
        if kind:
            data['player_tab'] = kind
        self._restore_fields()
        self._show_list_screen(kind)
        self.results_list.SetFocus()
        items = (f'vídeos {LIBRARY_NAMES[kind]}' if kind in LIBRARY_NAMES
                 else 'vídeos do perfil' if data.get('profile_list') else 'resultados')
        self.status(f'{len(self._results)} {items}. Enter abre; {self._feed_shortcut()} volta ao feed.')

    def reload(self, event=None):
        if self.current():
            self.current().Reload()
        else:
            self.status('Use Ctrl+1 para abrir TikTok, Ctrl+2 para Instagram, Ctrl+3 para YouTube ou Ctrl+4 para Kwai.')

    def new_window(self, event):
        url = event.GetURL()
        if urlsplit(url).scheme != 'https':
            self.status('Esse link exige um aplicativo externo e não foi aberto.')
            return
        # Let the WebView create the window: new_window_features receives it.
        event.Skip()

    def new_window_features(self, event):
        features = event.GetTargetWindowFeatures()
        self._open_login_window(features.GetChildWebView() if features else None)

    def _open_login_window(self, view):
        """Open an OAuth popup without replacing the platform page that requested it.

        The view comes from the page's own window.open: it keeps window.opener,
        which Google and others need to hand the login back to the platform.
        """
        platform = self._active_name
        popup = wx.Frame(self, title='Entrar na conta', size=(520, 760))
        if view is None or not view.Create(popup):
            popup.Destroy()
            self.status('Não foi possível abrir a janela de login.')
            return
        content = wx.BoxSizer(wx.VERTICAL)
        content.Add(view, 1, wx.EXPAND)
        popup.SetSizer(content)
        client = self.clients.get(platform)
        # Only TikTok's page tells whose account it is, so only there is a login confirmed.
        state = {'finished': False, 'confirms': platform == 'TikTok' and client is not None}
        if state['confirms']:
            # Already logged in, this window is something else: there is no login to confirm.
            client.read_own_profile(lambda url: state.update(confirms=not url))
        self._login_windows.add(popup)

        def follow(message, delay, generation, moved):
            self.status(message)
            wx.CallLater(delay, self._follow_login, platform, client, client.target_url, generation,
                         LOGIN_CHECKS, moved)

        def returned_to_platform(loaded_event):
            if state['finished'] or self._closing_app:
                loaded_event.Skip()
                return
            if belongs_to_platform(view.GetCurrentURL(), platform):
                # The page may still be handing the login to its opener, so
                # closing at once could lose it.
                wx.CallLater(LOGIN_RETURN_GRACE_MS, finish_if_still_open)
            loaded_event.Skip()

        def finish_if_still_open():
            if (state['finished'] or self._closing_app or popup not in self._login_windows
                    or not belongs_to_platform(view.GetCurrentURL(), platform)):
                return
            state['finished'] = True
            generation = client.generation if client else 0
            self._resume_after_login(platform)
            popup.Close()
            if state['confirms']:
                follow('Conferindo o login...', LOGIN_CHECK_MS, generation, moved=True)
            else:
                self.status('Atualizando a plataforma...')

        def close_requested(close_event):
            # The provider closes its window once the platform got the result.
            if state['finished'] or self._closing_app:
                return
            state['finished'] = True
            if state['confirms']:
                follow('A janela de login foi encerrada. Conferindo o login...', LOGIN_RETURN_GRACE_MS,
                       client.generation, moved=False)
            elif platform == 'TikTok':
                self.status('A janela foi encerrada.')
            else:
                self.status('A janela de login foi encerrada. Aguarde a página atualizar ou use F6 para conferir.')
            wx.CallAfter(lambda: popup.Close() if popup in self._login_windows else None)

        def closed(close_event):
            by_person = not state['finished'] and not self._closing_app
            state['finished'] = True
            self._login_windows.discard(popup)
            if by_person and state['confirms']:
                # The page is not loaded again: the person may go on there with another way to log in.
                follow('A janela de login foi encerrada. Conferindo o login...', LOGIN_CHECK_MS,
                       client.generation, moved=True)
            close_event.Skip()

        view.Bind(html2.EVT_WEBVIEW_NEWWINDOW, self.new_window)
        view.Bind(EVT_WEBVIEW_NEWWINDOW_FEATURES, self.new_window_features)
        view.Bind(html2.EVT_WEBVIEW_LOADED, returned_to_platform)
        view.Bind(EVT_WEBVIEW_WINDOW_CLOSE_REQUESTED, close_requested)
        popup.Bind(wx.EVT_CLOSE, closed)
        popup.Show()
        wx.CallAfter(lambda: view.SetFocus() if popup in self._login_windows else None)

    def _login_check_over(self, platform, client):
        """Whether checking a login lost its sense; another login window answers for itself."""
        return self._closing_app or self.clients.get(platform) is not client or bool(self._login_windows)

    def _follow_login(self, platform, client, target, generation, checks=LOGIN_CHECKS, moved=False):
        """Watch the page after its login window ended, and say whether an account came in.

        The page finishes the login by itself, and may ask for a verification or a
        birth date first: loading it again meanwhile would throw the login away. It is
        loaded only once it shows the account, or once it is idle somewhere else, as on
        Explorar, a grid where no video control works. `moved`: that was already done,
        or must not be.
        """
        def again(dialog=None, checks=checks, moved=moved):
            if checks > 1:
                wx.CallLater(LOGIN_CHECK_MS, self._follow_login, platform, client, target, generation,
                             checks - 1, moved)
            else:
                logger.info('Login not confirmed by the page: platform=%s reloaded=%s dialog=%s', platform,
                            client.generation != generation,
                            'none' if not dialog else 'login' if dialog.get('login') else 'other')
                self._login_unconfirmed(platform, client, dialog)
                wx.CallLater(LOGIN_CHECK_MS, self._await_late_login, platform, client, target, generation)

        def account(profile_url):
            if self._login_check_over(platform, client):
                return
            if profile_url:
                self._login_confirmed(platform, client, target, generation)
            elif not client.read_dialog(looked):
                again()

        def looked(dialog):
            if self._login_check_over(platform, client):
                return
            current = client.view.GetCurrentURL()
            idle = client.generation != generation or checks < LOGIN_CHECKS
            if (dialog or moved or not idle or client.target_url != target or same_page_target(current, target)
                    or not belongs_to_platform(current, platform)
                    or urlsplit(current).path.startswith(LOGIN_PATHS)):
                again(dialog)
                return
            logger.info('Page left elsewhere after the login window closed: platform=%s', platform)
            self._resume_after_login(platform)
            again(checks=LOGIN_CHECKS, moved=True)

        if not self._login_check_over(platform, client) and not client.read_own_profile(account):
            again()

    def _await_late_login(self, platform, client, target, generation, checks=LOGIN_LATE_CHECKS):
        """Go on looking for the account after saying it did not show, without speaking."""
        def again():
            if checks > 1:
                wx.CallLater(LOGIN_CHECK_MS, self._await_late_login, platform, client, target, generation,
                             checks - 1)

        def account(profile_url):
            if self._login_check_over(platform, client):
                return
            if profile_url:
                self._login_confirmed(platform, client, target, generation)
            else:
                again()

        if not self._login_check_over(platform, client) and not client.read_own_profile(account):
            again()

    def _login_confirmed(self, platform, client, target, generation):
        """The page shows an account: free the feed and leave the page the login needed."""
        logger.info('Login confirmed by the page: platform=%s', platform)
        # The person was on the page only to log in, and that is over. A control they
        # already went back to keeps the focus, also while they are in another program,
        # when no control is found to have it.
        focused = wx.Window.FindFocus() if wx.GetApp() else None
        returning = platform == self._active_name and (
            self._pending_page_focus is not None or focused in (client.view, self, self.panel)
            or (focused is None and self.IsActive()))
        if returning and not client.active:
            # A search or a list had put the page to sleep: loaded like that it plays
            # nothing, and the Player would say it is loading for good.
            self.home()
        elif client.target_url == target and (
                client.generation == generation or not same_page_target(client.view.GetCurrentURL(), target)):
            # Never loaded again, the page may keep the login dialog over the feed.
            self._resume_after_login(platform)
        if platform != self._active_name:
            return
        if returning:
            self.focus_controls()
            page_key = action_shortcut('toggle_page_controls', self.shortcuts)
            self.status(f'Login no {platform} confirmado. Você voltou ao aplicativo; {page_key} vai para a página.')
        else:
            self.status(f'Login no {platform} confirmado.')

    def _login_unconfirmed(self, platform, client, dialog):
        """Say what the page shows instead of an account."""
        if platform != self._active_name:
            return
        # Already on the page, the key that enters it would take the person out of it.
        page_key = None if self._on_page() else action_shortcut('toggle_page_controls', self.shortcuts)
        if (dialog and dialog.get('login')) or urlsplit(client.view.GetCurrentURL()).path.startswith(LOGIN_PATHS):
            self.status(f'O {platform} ainda está pedindo login. '
                        + (f'Use {page_key} para continuar na página ou ' if page_key
                           else 'Continue nesta página ou use ')
                        + f'{self._feed_shortcut()} para recarregar o feed.')
        elif dialog:
            title = dialog.get('title')
            self.status(f'O {platform} está mostrando uma janela' + (f': “{title}”' if title else '')
                        + (f'. Use {page_key} para responder na página.' if page_key
                           else '. Responda nesta página.'))
        else:
            self.status(f'Não foi possível confirmar o login no {platform}. '
                        + (f'Use {page_key} para conferir na página ou ' if page_key
                           else 'Confira nesta página ou use ')
                        + f'{self._feed_shortcut()} para recarregar o feed.')

    def _resume_after_login(self, platform):
        """Load again what the app had open (the feed, or a chosen video), now logged in.

        Reloading the current page would keep the login or Explorar page the site moved to.
        """
        client = self.clients.get(platform)
        if client:
            client.navigate(client.target_url, quiet=client.quiet)
            self._reset_player_video(platform)

    def dispatch(self, action, argument=None):
        if action == 'toggle_auto_scroll':
            self.toggle_auto_scroll()
            return
        
        # Travas de segurança: se rolar manualmente ou pausar, pede pra monitorar o vídeo novamente
        if getattr(self, 'auto_scroll_enabled', False) and wx.GetApp():
            if action in ('next_video', 'previous_video', 'toggle_playback', 'play'):
                wx.CallLater(1500, self._start_dynamic_timer)

        if action == 'exit':
            self.Close()
            return
        if action == 'open_settings':
            from ui.settings_dialog import SettingsDialog
            from video_download import load_download_folder
            self._release_hotkey()
            dlg = SettingsDialog(self)
            try:
                if dlg.ShowModal() == wx.ID_OK:
                    self._download_folder = load_download_folder()
                    self.shortcuts, self.global_shortcuts = load_shortcut_settings()
                    self._load_window_settings()
                    self._apply_interface_setting()
                    self._configure_accelerators()
                    self._build_menu_bar()
                    # The Player's buttons carry their shortcuts in their names.
                    self._render_player()
            finally:
                dlg.Destroy()
                self._sync_system_hotkeys(self.IsActive())
            return
        if action in ('read_follow_status', 'toggle_follow') and self._tiktok_follow_verification_active():
            self.status('Aguarde a verificação do estado de seguimento terminar.')
            return
        if action == 'search':
            play_sound('pesquisar')
            if getattr(self, '_list_kind', None) and self.activities.GetSelection() == 2:
                self._stop_unopened_library()
            # A new search starts from an empty field; the last one stays in the list.
            self.query_field.ChangeValue('')
            self._focus_query()
            return
        if action == 'write_comment':
            self.write_comment()
            return
        if action == 'toggle_live_chat':
            if self._active_name != 'TikTok':
                self.status('O chat ao vivo está disponível apenas em transmissões do TikTok.')
                return
            if self._live_chat_open:
                self._close_live_chat(notify=True)
            else:
                self._open_live_chat()
            return
        if action == 'read_live_chat':
            if self._active_name != 'TikTok':
                self.status('O chat ao vivo está disponível apenas em transmissões do TikTok.')
                return
            client = self.clients.get('TikTok')
            if not client or not client.active:
                self.status('Abra o TikTok antes de ler o chat.')
                return
            client.execute('read_live_chat', None, lambda result: self._on_live_chat_read(result))
            return
        if not self.current():
            self.status('Use Ctrl+1 para abrir TikTok, Ctrl+2 para Instagram, Ctrl+3 para YouTube ou Ctrl+4 para Kwai.')
            return
        name = self._active_name
        client = self.clients[name]

        if action == 'open_profile':
            profile_url = self.platform_data.get(name, {}).get('profile_url')
            if not profile_url:
                self.status('Perfil não encontrado para o vídeo atual.')
                return
            data = self.platform_data[name]
            for key in ('library', 'player_tab'):
                data.pop(key, None)
            self._cancel_library()
            # The profile's grid is read like a search, on a hidden page, and opens as
            # a list in the network's own order: pinned posts first, then newest to
            # oldest. Nothing plays until the person picks a video from it.
            data.update(results=(), result_index=0, search_url=profile_url, profile_list=True,
                        is_list_mode=False, instagram_search_fallbacks=[])
            self._restore_fields()
            client.set_active(False)
            self._show_list_screen()
            self.results_list.SetFocus()
            if not self._start_search_worker(name, profile_url):
                self._search_on_page(name, profile_url)
            self._set_search_loading(True)
            self.status(f'Carregando os vídeos do perfil no {name}. A lista abre quando eles chegarem.')
            return

        is_list_mode = self.platform_data.get(name, {}).get('is_list_mode', False)
        if (not is_list_mode and not client.active and self._results
                and action in ('next_video', 'previous_video')):
            # The list is on screen and no video is open yet: Alt+Down/Up open
            # the item below/above the selection instead of failing silently.
            step = 1 if action == 'next_video' else -1
            current = self.results_list.GetSelection()
            target = 0 if current == wx.NOT_FOUND else current + step
            if 0 <= target < len(self._results):
                self.results_list.SetSelection(target)
                self.open_result()
            else:
                self.status('Fim da lista de vídeos.' if step > 0 else 'Início da lista de vídeos.')
            return
        if is_list_mode:
            if action == 'next_video':
                current = self.results_list.GetSelection()
                if current + 1 < len(self._results):
                    self.results_list.SetSelection(current + 1)
                    self.open_result()
                else:
                    self.status('Fim da lista de vídeos.')
                return
            elif action == 'previous_video':
                current = self.results_list.GetSelection()
                if current > 0:
                    self.results_list.SetSelection(current - 1)
                    self.open_result()
                else:
                    self.status('Início da lista de vídeos.')
                return
        
        if client.pending:
            if action in ('next_video', 'previous_video', 'toggle_playback', 'play'):
                # A global media-key hotkey can arrive while WebView2 is
                # still finishing the previous command -- notably next/
                # previous can take up to several seconds while the window
                # is backgrounded, since the page's own feed navigation
                # needs to actually render to confirm the change. Without
                # this, a play/pause pressed in that window was silently
                # dropped instead of queued like next/previous already
                # were, going unnoticed until the user came back to a
                # video that never paused. Keep the last requested action
                # instead of silently losing it.
                self.platform_data.setdefault(name, {})['queued_navigation'] = action
                self.status('Comando de navegação recebido. Ele será executado assim que o vídeo terminar de carregar.')
                return
            if action not in ('refresh_info', 'collect_search_results'):
                self.status('Carregando o vídeo selecionado. Aguarde um instante antes de usar outro atalho.')
            return
        logger.info('Command requested: platform=%s action=%s', name, action)
        focused = wx.Window.FindFocus()
        restore_focus = focused if focused and focused is not self.current() else None
        def completed(result):
            if self._closing_app:
                return
            self._result(name, action, argument, result)
            platform_state = self.platform_data.get(name)
            queued = platform_state.pop('queued_navigation', None) if isinstance(platform_state, dict) else None
            if queued and name == self._active_name and self.clients.get(name) is client:
                wx.CallAfter(self.dispatch, queued)
            if name == self._active_name and self.IsActive() and action not in ('open_comments', 'post_comment', 'collect_search_results', 'close_comments'):
                if restore_focus and wx.Window.FindFocus() is self.current():
                    restore_focus.SetFocus()
        


        if action == 'open_comments':
            self.status(f'Carregando comentários no {name}...')
        page_action = 'seek' if action in SEEK_SECONDS else COMMANDS.get(action, action)
        client.execute(page_action,
                       SEEK_SECONDS.get(action, argument), completed)

    def _start_tiktok_follow_verification(self, action, result):
        """Keep the player document intact while inspecting the author's profile."""
        if self._active_name != 'TikTok' or action not in ('read_follow_status', 'toggle_follow'):
            return False
        from ui.background_follow import BackgroundFollow
        data = self.platform_data['TikTok']
        profile_url = result.get('profile_url')
        if not profile_url:
            return False
        if data.get('follow_verification'):
            return True
        context = {
            'toggle': action == 'toggle_follow',
            'expected_state': result.get('expected_state'),
            'author': result.get('author') or 'este autor',
            'read_for_feed_click': action == 'toggle_follow' and result.get('needs_follow_state'),
            'status_only': action == 'read_follow_status',
            # The answer is about this video's author, and only names its menu item.
            'link': data.get('link'),
            'profile_url': profile_url,
        }
        data['follow_verification'] = context

        def completed(result):
            if data.get('follow_verification') is not context:
                return
            self._finish_tiktok_follow_verification(result)

        try:
            # TikTok accepts the social gesture in the visible feed, not in
            # a hidden WebView. The profile is used only to read a missing
            # state; the actual click always returns to the active video.
            worker = BackgroundFollow(self, profile_url, False, completed)
            context['worker'] = worker
            worker.start()
        except Exception:
            logger.exception('Could not start background follow verification')
            completed({'ok': False, 'error': 'Não foi possível consultar o seguimento.'})
        return True

    def _finish_tiktok_follow_verification(self, result):
        context = self.platform_data['TikTok'].pop('follow_verification', None)
        if not context:
            return
        worker = context.get('worker')
        if worker:
            worker.close()
        author = context['author']
        state = result.get('state')
        data = self.platform_data['TikTok']
        same_video = bool(context.get('link')) and context.get('link') == data.get('link')
        logger.info('TikTok follow check: expected=%s profile=%s', context.get('expected_state'),
                    state if result.get('ok') is True else None)
        if result.get('ok') is True and isinstance(state, bool) and same_video:
            # Confirmed by the author's profile: the Ações menu says what choosing it will do.
            data['following'] = state
        if context.get('status_only'):
            if result.get('ok') is True and isinstance(state, bool):
                message = f'Você segue {author}.' if state else f'Você não segue {author}.'
            else:
                message = result.get('error') or 'Não foi possível confirmar o estado de seguimento.'
            self.platform_data['TikTok']['last_follow_message'] = message
            if not self._closing_app:
                self.status(message)
            return
        if context.get('read_for_feed_click'):
            if result.get('ok') is not True or not isinstance(state, bool):
                message = result.get('error') or 'Não foi possível confirmar o estado de seguimento.'
            else:
                client = self.clients.get('TikTok')
                if not same_video:
                    # The state read belongs to the author chosen; another video is on screen now.
                    message = 'O vídeo mudou. Escolha Seguir de novo no vídeo atual.'
                elif client and not client.pending:
                    def clicked(response):
                        # The wait was already announced when the choice was made.
                        if isinstance(response, dict):
                            response = {**response, 'follow_continued': True}
                        self._result('TikTok', 'toggle_follow', None, response)
                    client.execute('toggle_follow', {'known_follow_state': state,
                                                     'profile_url': context.get('profile_url')}, clicked)
                    return
                else:
                    message = 'O vídeo ainda está carregando. Tente novamente em alguns instantes.'
            self.platform_data['TikTok']['last_follow_message'] = message
            if not self._closing_app:
                self.status(message)
            return
        if result.get('ok') is True and isinstance(state, bool):
            if context['toggle']:
                if state is context.get('expected_state'):
                    message = (f'Você começou a seguir {author}.' if state
                               else f'Você deixou de seguir {author}.')
                else:
                    message = f'O TikTok não confirmou a alteração de seguimento de {author}.'
            else:
                message = (f'Você segue {author}.' if state
                           else f'Você não segue {author}.')
        else:
            message = result.get('error') or 'Não foi possível confirmar o estado de seguimento.'
        logger.info('Background follow result: %s', message)
        self.platform_data['TikTok']['last_follow_message'] = message
        if not self._closing_app:
            self.status(message)

    # Compatibility hooks retained for callers of the former native window.
    def _dispatch_shortcut(self, action):
        self.dispatch(action)

    def _run_video_command(self, action, argument=None):
        self.dispatch(action, argument)

    def _result(self, name, action, argument, result):
        if action == 'post_comment':
            self.publish_button.Enable()
        # Alt+V asked to land in the text field once the comments are loaded.
        focus_entry = action == 'open_comments' and self.platform_data.get(name, {}).pop('focus_comment_entry', False)
        if result.get('ignored'):
            return
        if name == 'TikTok' and action == 'profile_follow':
            if result.get('ok') is True:
                logger.info('TikTok profile follow verification completed: state=%s', result.get('state'))
            else:
                logger.warning('TikTok profile follow verification failed: %s', result.get('error'))
            self._finish_tiktok_follow_verification(result)
            return
        if result.get('ok') is not True:
            logger.warning('Command failed: platform=%s action=%s message=%s details=%s',
                           name, action, result.get('error'), result.get('details'))
            if action == 'own_profile' and self.platform_data.get(name, {}).pop('library_guess', None):
                # No account to confirm the remembered profile: its list must not open.
                self.platform_data[name].pop('library_unconfirmed', None)
                self._cancel_library()
            self._platform_error(name, result.get('error') or 'A rede não confirmou o comando.')
            return
        logger.info('Command completed: platform=%s action=%s', name, action)
        data = self.platform_data[name]
        if action in ('toggle_like', 'toggle_favorite'):
            data.pop('library_lists', None)
        for field in ('author', 'description', 'link', 'comments', 'profile_url'):
            if field in result:
                data[field] = result[field]
        apply_player_result(data, action, result)
        if 'author' in result or 'description' in result:
            # The video is on screen now: ask what its buttons should say.
            self._read_player_states(name=name)
        active = name == self._active_name
        if name == 'TikTok' and action == 'own_profile':
            guess = data.pop('library_guess', None)
            if argument in LIBRARY_NAMES and result.get('profile_url'):
                data['own_profile_url'] = result['profile_url']
                if guess == result['profile_url']:
                    # The remembered profile was right and is already being read.
                    self.clients['TikTok'].set_active(False)
                    unconfirmed = data.pop('library_unconfirmed', None)
                    if unconfirmed:
                        worker, raw, finished = unconfirmed
                        self._library_update(worker, 'TikTok', argument, raw, finished)
                    return
                if guess:
                    logger.info('Library: the remembered profile changed; reading again')
                    # Nothing of the other account may stay on screen to be opened.
                    data.pop('library_lists', None)
                    self._reset_library_state('TikTok')
                self._start_library_worker('TikTok', argument, result['profile_url'])
            else:
                self._set_search_loading(False)
                self.status('Não foi possível identificar o seu perfil.')
            return
        if 'results' in result:
            # Any other list replaces the liked/saved one still loading.
            self._cancel_library()
            data.pop('library', None)
            if name == 'TikTok':
                normalize = normalize_search_results
            elif name == 'YouTube':
                normalize = normalize_youtube_results
            elif name == 'Kwai':
                normalize = normalize_kwai_results
            else:
                normalize = normalize_reel_results
            normalized = normalize(result['results'])
            data['results'] = normalized
            data['result_index'] = 0
        if active:
            self._restore_fields()
        if name == 'TikTok' and action == 'read_follow_status':
            if self._start_tiktok_follow_verification(action, result):
                self.status('Um momento, consultando se você segue.')
                return
        if name == 'TikTok' and action == 'toggle_follow' and result.get('follow_click_sent'):
            # Clicked but not yet confirmed: the menu goes back to naming both choices.
            data.pop('following', None)
            # Only whether TikTok answered the click: nothing about the account.
            logger.info('TikTok follow answer seen: %s follow_status=%s', result.get('follow_commit') is True,
                        result.get('follow_status') if isinstance(result.get('follow_status'), int) else None)
        if (name == 'TikTok' and action == 'toggle_follow'
                and self._start_tiktok_follow_verification(action, result)):
            if not result.get('follow_continued'):
                self.status('Um momento, alterando o seguimento de ' +
                            data.get('author', 'este autor') + '.')
            return
        message = 'Comando concluído.'
        if action in SEEK_SECONDS:
            position = round(result.get('position', 0))
            message = f'Posição: {position // 60} minutos e {position % 60} segundos.'
        if action in ('next_video', 'previous_video', 'refresh_info'):
            message = None
            if action == 'refresh_info' and name == 'TikTok' and active:
                message = self._live_chat_hint() or None
        elif action == 'read_author':
            message = 'Autor: ' + data.get('author', 'Não encontrado')
        elif action == 'read_follow_status':
            message = 'Status de seguimento: ' + data.get('author', 'Não encontrado')
        elif action == 'read_description':
            message = 'Descrição: ' + data.get('description', 'Não encontrada')
        elif action == 'copy_link' and active:
            if result.get('nativeCopied'):
                self.status('Link copiado.')
                return
            self._copy_link(name, result.get('link'))
            return
        elif action in ('toggle_playback', 'play'):
            message = 'Vídeo pausado.' if result.get('paused') else 'Reproduzindo vídeo.'
            if action == 'play' and name == 'TikTok' and active:
                # A link to a live starts by playing it, with no details read.
                message = f'{message} {self._live_chat_hint()}'.strip()
            # A list item opens in a fresh document.  Playback confirms that
            # its player exists; only then can the page return the matching
            # author, description and profile URL.
            if action == 'play' and data.pop('refresh_after_play', False) and active:
                self.dispatch('refresh_info')
        elif action in ('volume_up', 'volume_down'):
            message = f"Volume: {round(result.get('volume', 0) * 100)}%."
        elif action in ('speed_up', 'speed_down'):
            rate = f"{result.get('playbackRate', 1):g}".replace('.', ',')
            message = f"Velocidade: {rate}x."
        elif action == 'toggle_mute':
            message = 'Som desativado.' if result.get('muted') else 'Som ativado.'
        elif action == 'toggle_like':
            message = 'Curtida adicionada.' if result.get('state') else 'Curtida removida.'
        elif action == 'toggle_favorite':
            message = 'Vídeo salvo.' if result.get('state') else 'Vídeo removido dos salvos.'
        elif action == 'not_interested':
            message = 'Anúncio ocultado.' if result.get('ad') else 'Vídeo marcado como não tenho interesse.'
            if result.get('follow_up'):
                message = ('Marcado como não tenho interesse. A plataforma abriu um painel para escolher o motivo; '
                           'use F6 para escolher ou fechar.')
            elif result.get('advance') and active:
                # Some platforms skip the video themselves; the page reports when it did not.
                message += ' Passando ao próximo vídeo.'
                wx.CallAfter(self.dispatch, 'next_video')
        elif action == 'toggle_follow' and name == 'TikTok':
            message = 'Não foi possível identificar o perfil para confirmar o seguimento.'
        elif action == 'toggle_follow':
            message = 'Você começou a seguir este autor.' if result.get('state') else 'Você deixou de seguir este autor.'
        elif action == 'post_comment':
            # The text is cleared only after the network showed the comment.
            reply = isinstance(argument, dict) and bool(argument.get('replyTo'))
            posted_text = argument.get('text') if isinstance(argument, dict) else str(argument or '')
            self.comment_entry.Clear()
            self._set_reply_target(None)
            data['comment_posted'] = 'Resposta publicada.' if reply else 'Comentário publicado.'
            data['focus_comment_text'] = posted_text
            message = f"{data['comment_posted']} Atualizando a lista de comentários."
            wx.CallAfter(self.dispatch, 'open_comments')
        elif action == 'open_comments' and active and data.get('comment_posted') and self.activities.GetSelection() != 1:
            # The person left the comments while the list was refreshed: no screen change.
            data.pop('comment_posted', None)
            data.pop('focus_comment_text', None)
            self.SetStatusText('Lista de comentários atualizada.')
            return
        elif (action == 'open_comments' and active and not data.get('comments') and not focus_entry
              and not data.get('comment_posted')):
            # Nothing to read: the comments screen would only hold an empty list, so
            # the person stays in the player. Alt+V still opens it to write the first one.
            message = comments_loaded_message(0, result.get('empty'))
            if result.get('empty') == 'none':
                message += f" {action_shortcut('write_comment', self.shortcuts)} escreve o primeiro."
            data.pop('focus_comment_text', None)
            if self.activities.GetSelection() == 1 and self._show_player_page():
                # Back where the person was in the player, without the player's own
                # announcement covering why the list is empty.
                target = getattr(self, 'player_focus_target', None)
                if target is not None:
                    target.SetFocus()
        elif action == 'open_comments' and active:
            self.activities.SetSelection(1)
            self.current().SetCanFocus(False)
            message = comments_loaded_message(len(data.get('comments', [])), result.get('empty'))
            # An order chosen earlier still applies: say so, or say it could not.
            order = getattr(self, '_comment_order', 'network')
            if order in ORDER_UNAVAILABLE and getattr(self, '_comment_items', None):
                message += ' ' + (ORDER_ANNOUNCEMENTS[order] if order_has_data(self._comment_items, order)
                                  else ORDER_UNAVAILABLE[order])
            posted = data.pop('comment_posted', None)
            if focus_entry:
                self.comment_entry.SetFocus()
                message += ' Escreva o comentário e pressione Enter para publicar.'
            elif not (posted and not getattr(self, '_comment_items', None)):
                # The published comment, when listed, was selected as the list was drawn.
                # An empty list after publishing leaves the person in the field they wrote in.
                self.comments_list.SetFocus()
            if posted:
                # "Publicado" was already said when the network confirmed it; now only
                # what the refreshed list shows, after the item the focus reached.
                if getattr(self, '_posted_comment_found', None) is True:
                    note = 'Seu comentário está selecionado.'
                else:
                    note = 'Seu comentário ainda não aparece na lista; a rede pode levar alguns instantes.'
                self.status(f'{note} {message}', interrupt=False)
                message = None
        elif action == 'close_comments' and active:
            self.focus_controls()
            return
        elif action == 'collect_search_results' and active:
            profile = data.get('profile_list', False)
            if profile and not self._results:
                # The page stays active: F6 reaches a login the profile may ask for.
                self._set_search_loading(False)
                self._focus_query()
                message = 'Nenhum vídeo foi encontrado neste perfil. Verifique se a plataforma pede login (F6).'
            elif name == 'Instagram' and not self._results and self._try_instagram_search_fallback(data):
                return
            else:
                self._set_search_loading(False)
                self.clients[name].set_active(False)
                self._show_list_screen()
                if self._results:
                    self.results_list.SetFocus()
                    play_sound('lista')
                    message = search_done_message(len(self._results), profile=profile)
                else:
                    self._focus_query()
                    message = 'Nenhum vídeo encontrado. Verifique sua pesquisa ou se a plataforma pede login (F6).'
        elif action == 'diagnostics':
            message = result.get('message', 'Página incorporada conectada.')
            report = result.get('report') or message
            logger.info('Diagnostics message: platform=%s %s', name, message)
            logger.info('Diagnostics report: platform=%s %s', name, report)
            if active and _copy_text_to_clipboard(report):
                message += ' Diagnóstico copiado para a área de transferência.'
        if active and message:
            self.status(message)

    def _copy_link(self, name, value):
        try:
            if name == 'TikTok':
                link = validate_search_result_url(value)
            elif name == 'YouTube':
                link = validate_youtube_url(value)
            elif name == 'Kwai':
                link = validate_kwai_url(value)
            else:
                link = validate_reel_url(value)
        except (ValueError, VideoControlError):
            self.status('Não foi possível identificar um link válido para o vídeo.')
            return
        success = _copy_text_to_clipboard(link)
        self.status('Link copiado.' if success else 'Não foi possível copiar o link.')

    def _on_live_chat_incoming(self, text):
        if self._closing_app or not text:
            return
        now = time.time()
        last_time = getattr(self, '_last_chat_time', 0)
        last_text = getattr(self, '_last_chat_text', '')
        if text == last_text and (now - last_time) < 0.2:
            return
        self._last_chat_time = now
        self._last_chat_text = text

        messages = getattr(self, '_live_chat_messages', None)
        chat_list = getattr(self, 'live_chat_list', None)
        if isinstance(messages, list) and chat_list is not None:
            try:
                messages.append(text)
                if len(messages) > 600:
                    messages = messages[-500:]
                    self._live_chat_messages = messages
                    chat_list.Set(messages)
                else:
                    chat_list.Append(text)

                focused = wx.Window.FindFocus() if wx.GetApp() else None
                # Se o usuário NÃO estiver com foco na lista, atualiza seleção para a última.
                # Se o usuário estiver na lista navegando, NUNCA mude a seleção para não travar a navegação.
                if getattr(self, '_live_chat_open', False) and focused != chat_list:
                    new_idx = len(messages) - 1
                    chat_list.SetSelection(new_idx)
                    details = getattr(self, 'live_chat_details_field', None)
                    if details is not None:
                        details.ChangeValue(text)
                        details.SetName(
                            f'Detalhes da mensagem {new_idx + 1} de {len(messages)}, somente leitura'
                        )
            except Exception as error:
                logger.warning('Erro ao atualizar lista do chat da live: %s', error)
        if not speak_with_accessible_output(text, interrupt=False) and not speak_with_nvda(text):
            raise_uia_notification(self.status_field, text)

    def _on_live_chat_toggled(self, result):
        if isinstance(result, dict) and result.get('ignored'):
            self.status('Aguarde o comando anterior terminar e tente novamente.')
            return
        if not result or not result.get('ok'):
            self._live_chat_open = False
            error = result.get('error') if isinstance(result, dict) else None
            self.status(error or 'Não foi possível alternar a leitura do chat da live.')
            return
        if result.get('active'):
            self._live_chat_open = True
            messages = result.get('messages') or []
            self._live_chat_messages = list(messages)
            self.live_chat_list.Set(self._live_chat_messages)
            self.activities.SetSelection(3)
            if self._live_chat_messages:
                last_idx = len(self._live_chat_messages) - 1
                self.live_chat_list.SetSelection(last_idx)
                last_msg = self._live_chat_messages[last_idx]
                self.live_chat_details_field.ChangeValue(last_msg)
                self.live_chat_details_field.SetName(
                    f'Detalhes da mensagem {len(self._live_chat_messages)} de {len(self._live_chat_messages)}, somente leitura'
                )
            else:
                self.live_chat_details_field.ChangeValue('Aguardando novas mensagens do chat...')
                self.live_chat_details_field.SetName('Detalhes da mensagem selecionada no chat da live, somente leitura')
            self.live_chat_list.SetFocus()
            self.status('Chat da live aberto. Use as setas para rolar pelas mensagens; Esc ou Alt+Shift+T fecha o chat.')
            if self._live_chat_messages:
                latest = self._live_chat_messages[-1]
                if not speak_with_accessible_output(latest) and not speak_with_nvda(latest):
                    raise_uia_notification(self.status_field, latest)
        else:
            self._close_live_chat(notify=True)

    def _on_live_chat_read(self, result):
        if isinstance(result, dict) and result.get('ignored'):
            self.status('Aguarde o comando anterior terminar e tente novamente.')
            return
        if not result or not result.get('ok'):
            error = result.get('error') if isinstance(result, dict) else None
            self.status(error or 'Não foi possível ler as mensagens do chat da live.')
            return
        messages = result.get('messages') or []
        if messages:
            summary = ' | '.join(messages)
            self.status(f'Chat da live ({len(messages)} mensagens): {summary}')
        else:
            self.status('Nenhuma mensagem encontrada no chat da live no momento.')

    def search(self, event=None):
        query = self.query_field.GetValue().strip()
        if not query:
            self.status('Digite o que deseja pesquisar.')
            return
        if len(query) > 300:
            self.status('O termo de pesquisa é muito longo. Use até 300 caracteres.')
            return
        if not self.current():
            self.status('Use Ctrl+1 para abrir TikTok, Ctrl+2 para Instagram, Ctrl+3 para YouTube ou Ctrl+4 para Kwai.')
            return
        name = self._active_name
        if self.clients[name].pending:
            self.status('Aguarde o comando anterior.')
            return
        for key in ('profile_list', 'library', 'player_tab'):
            self.platform_data[name].pop(key, None)
        self._cancel_library()
        if name == 'TikTok':
            url = search_url(query)
        elif name == 'YouTube':
            # YouTube's Shorts search filter keeps ordinary long-form videos
            # out of the results that this player can open.
            url = 'https://www.youtube.com/results?search_query=' + quote_plus(query) + '&sp=EgIYAQ%253D%253D'
        elif name == 'Kwai':
            # O Kwai busca em /discover/<termo>; /search?query= responde 404.
            url = 'https://www.kwai.com/discover/' + quote(query, safe='')
        else:
            url = 'https://www.instagram.com/explore/search/keyword/?q=' + quote_plus(query)
        self.platform_data[name]['results'] = ()
        self.platform_data[name]['result_index'] = 0
        self.platform_data[name]['search_url'] = url
        self.platform_data[name]['instagram_search_fallbacks'] = (
            list(instagram_fallback_queries(query)) if name == 'Instagram' else []
        )
        self._restore_fields()
        self.platform_data[name]['is_list_mode'] = False
        # The video on screen stops: the results come from a page of their own.
        self.clients[name].set_active(False)
        if not self._start_search_worker(name, url):
            self._search_on_page(name, url)
        self._set_search_loading(True)
        self.status(f'Pesquisando {query} no {name}. A lista abre quando os resultados chegarem.')

    def _try_instagram_search_fallback(self, data):
        fallbacks = data.get('instagram_search_fallbacks', [])
        if not fallbacks:
            return False
        query = fallbacks.pop(0)
        data['results'] = ()
        data['result_index'] = 0
        self._restore_fields()
        self.clients['Instagram'].set_active(True)
        url = 'https://www.instagram.com/explore/search/keyword/?q=' + quote_plus(query)
        self.clients['Instagram'].navigate(
            url, lambda: self.dispatch('collect_search_results')
            if self._active_name == 'Instagram' else None,
            quiet=True,
        )
        self.status(f'Não houve resultado para a frase inteira. Tentando no Instagram: {query}.')
        return True

    def open_result(self, event=None):
        index = self.results_list.GetSelection()
        if not 0 <= index < len(self._results):
            if getattr(self, '_search_loading', False) is True:
                self.status('A lista ainda está carregando.')
            elif getattr(self, '_list_kind', None) is None:
                self.status('Selecione um resultado da pesquisa.')
            else:
                self.status('A lista está vazia.')
            return
        if self.clients[self._active_name].pending:
            self.status('Aguarde o comando anterior.')
            return
        if getattr(self, '_live_chat_open', False):
            self._close_live_chat(notify=False)
        name = self._active_name
        self.platform_data[name]['result_index'] = index
        self.platform_data[name]['is_list_mode'] = True
        self.platform_data[name]['refresh_after_play'] = True
        self.clients[name].set_active(True)
        self.clients[name].open_video(self._results[index].url,
                                      lambda: self.dispatch('play') if name == self._active_name else None)
        self._reset_player_video(name)
        if getattr(self, 'player_focus_target', None) is getattr(self, 'player_tabs', None):
            # The video opens below the tabs: the Player starts at its description, not above it.
            self.player_focus_target = self.description_link
        self.focus_controls()
        self.status(f'Abrindo vídeo. Esc volta à lista; {self._feed_shortcut()} volta ao feed.')

    def _closing(self, event):
        self._closing_app = True
        if getattr(self, '_live_chat_open', False):
            self._close_live_chat(notify=False)
        for popup in tuple(self._login_windows):
            popup.Destroy()
        self._login_windows.clear()
        transfer = getattr(self, '_browser_download', None)
        if transfer:
            transfer.finish(None, 'Aplicativo fechado.')
        context = self.platform_data.get('TikTok', {}).pop('follow_verification', None)
        if context and context.get('worker'):
            context['worker'].close()
        # Closing while a list loads: the indicator must not outlive the window.
        self._search_progress_timer.Stop()
        self._stop_tab_timer()
        self._cancel_library()
        self._release_hotkey()
        if getattr(self, '_link_server', None):
            self._link_server.close()
        for client in self.clients.values():
            client.close()
        event.Skip()
