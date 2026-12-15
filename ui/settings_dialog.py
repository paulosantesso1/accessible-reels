import os
import sys
import threading
from pathlib import Path

import wx

from video_download import (bundled_ytdlp_path, load_download_settings, save_download_settings, settings_path, update_ytdlp)
from link_router import get_preferred_browser, registered_browsers, set_preferred_browser
from .shortcuts import (DEFAULT_GLOBAL_ACTIONS, DEFAULT_SHORTCUTS, SHORTCUT_DEFINITIONS, can_be_global,
                        display_shortcut, load_shortcut_settings,
                        save_shortcut_settings, shortcut_from_event)

AUTOMATIC_BROWSER = "Navegador padrão do Windows (automático)"


class ShortcutCaptureDialog(wx.Dialog):
    def __init__(self, parent, action_label):
        super().__init__(parent, title="Alterar atalho", size=(450, 190))
        self.value = None
        panel = wx.Panel(self)
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(wx.StaticText(panel, label=f"Novo atalho para {action_label}. Pressione a combinação desejada."), 0, wx.ALL, 15)
        self.feedback = wx.StaticText(panel, label="Aguardando atalho...")
        box.Add(self.feedback, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 15)
        cancel = wx.Button(panel, wx.ID_CANCEL, "Cancelar")
        box.Add(cancel, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        panel.SetSizer(box)
        self.Bind(wx.EVT_CHAR_HOOK, self._capture)

    def _capture(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self.EndModal(wx.ID_CANCEL)
            return
        value = shortcut_from_event(event)
        if value:
            self.value = value
            self.EndModal(wx.ID_OK)
        else:
            self.feedback.SetLabel("Essa tecla não pode ser usada. Tente outra combinação.")


class SettingsDialog(wx.Dialog):
    def __init__(self, parent):
        super().__init__(parent, title="Configurações", size=(680, 520))
        self.settings_file = settings_path()
        self.current_folder = Path.home() / "Downloads"
        self.check_ytdlp = True
        self.avoid_real_minimize = True
        self.interface_hidden = False
        self.shortcuts, self.global_shortcuts = load_shortcut_settings()
        self._initial_shortcuts = dict(self.shortcuts)
        self._initial_global_shortcuts = set(self.global_shortcuts)
        self._load_settings()
        self._build_ui()

    def _load_settings(self):
        try:
            value = load_download_settings(path=self.settings_file)
            folder = value.get("folder")
            if folder and Path(folder).is_absolute():
                self.current_folder = Path(folder)
            self.check_ytdlp = value.get("check_ytdlp_updates", True)
            self.avoid_real_minimize = value.get("avoid_real_minimize", True)
            self.interface_hidden = value.get("interface_hidden", False) is True
        except Exception:
            pass
        try:
            self.available_browsers = registered_browsers()
            self.preferred_browser = get_preferred_browser()
        except Exception:
            self.available_browsers = {}
            self.preferred_browser = None

    def _build_ui(self):
        root = wx.Panel(self)
        outer = wx.BoxSizer(wx.VERTICAL)
        notebook = wx.Notebook(root)
        notebook.AddPage(self._general_page(notebook), "&Geral")
        notebook.AddPage(self._window_page(notebook), "&Janela")
        notebook.AddPage(self._shortcuts_page(notebook), "&Atalhos")
        outer.Add(notebook, 1, wx.EXPAND | wx.ALL, 8)
        buttons = wx.StdDialogButtonSizer()
        save = wx.Button(root, wx.ID_OK, "&Salvar")
        cancel = wx.Button(root, wx.ID_CANCEL, "Cancelar")
        buttons.AddButton(save); buttons.AddButton(cancel); buttons.Realize()
        save.Bind(wx.EVT_BUTTON, self.on_save)
        outer.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
        root.SetSizer(outer)

    def _general_page(self, notebook):
        panel = wx.Panel(notebook)
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(wx.StaticText(panel, label="Pasta de download dos vídeos:"), 0, wx.ALL, 5)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.folder_text = wx.TextCtrl(panel, value=str(self.current_folder), style=wx.TE_READONLY)
        self.folder_text.SetName("Pasta de download dos vídeos")
        browse = wx.Button(panel, label="&Alterar pasta de downloads...")
        browse.Bind(wx.EVT_BUTTON, self.on_browse)
        row.Add(self.folder_text, 1, wx.RIGHT, 5); row.Add(browse)
        box.Add(row, 0, wx.EXPAND | wx.ALL, 5)
        if getattr(self, "available_browsers", None):
            box.Add(wx.StaticText(panel, label="&Navegador para outros links (músicas, páginas web):"), 0, wx.ALL, 5)
            browser_names = list(self.available_browsers.keys())
            self.browser_choice = wx.Choice(panel, choices=[AUTOMATIC_BROWSER] + browser_names)
            self.browser_choice.SetName("Navegador para outros links (músicas, páginas web)")
            if self.preferred_browser in browser_names:
                self.browser_choice.SetStringSelection(self.preferred_browser)
            else:
                self.browser_choice.SetSelection(0)
            box.Add(self.browser_choice, 0, wx.EXPAND | wx.ALL, 5)
        self.cb_auto_update = wx.CheckBox(panel, label="Verificar a&tualizações do motor de download automaticamente ao abrir")
        self.cb_auto_update.SetValue(self.check_ytdlp)
        box.Add(self.cb_auto_update, 0, wx.ALL, 5)
        update = wx.Button(panel, label="Verificar atualização do motor a&gora")
        update.Bind(wx.EVT_BUTTON, self.on_manual_update)
        box.Add(update, 0, wx.ALL, 5)
        panel.SetSizer(box)
        return panel

    def _window_page(self, notebook):
        panel = wx.Panel(notebook)
        box = wx.BoxSizer(wx.VERTICAL)
        self.cb_avoid_minimize = wx.CheckBox(panel, label=(
            "Manter o app funcionando ao minimizar, em vez de minimizar de "
            "&verdade (recomendado)"))
        self.cb_avoid_minimize.SetValue(self.avoid_real_minimize)
        self.cb_avoid_minimize.SetToolTip(
            "O WebView2 tem uma limitação conhecida: comandos como avançar/voltar "
            "vídeo e a rolagem automática podem travar até a janela ser restaurada "
            "quando minimizada de verdade. Com esta opção marcada, minimizar move a "
            "janela para fora da tela em vez de usar a minimização do Windows, "
            "evitando esse travamento; o ícone na barra de tarefas continua "
            "trazendo a janela de volta normalmente.")
        box.Add(self.cb_avoid_minimize, 0, wx.ALL, 5)
        self.cb_interface_hidden = wx.CheckBox(panel, label="Manter a &interface oculta nos vídeos")
        self.cb_interface_hidden.SetValue(self.interface_hidden)
        self.cb_interface_hidden.SetToolTip(
            "O mesmo que o Ocultar interface (Alt+O): os vídeos do feed, da pesquisa "
            "e das listas tocam atrás de uma página vazia, e a escolha vale ao abrir o "
            "aplicativo de novo.")
        box.Add(self.cb_interface_hidden, 0, wx.ALL, 5)
        box.Add(wx.StaticText(panel, label="Links de vídeo compartilhados por outros aplicativos:"), 0, wx.LEFT | wx.TOP, 5)
        default_apps = wx.Button(panel, label="&Definir como aplicativo padrão para links de vídeo...")
        default_apps.Bind(wx.EVT_BUTTON, self.on_open_default_apps)
        box.Add(default_apps, 0, wx.ALL, 5)
        panel.SetSizer(box)
        return panel

    def _shortcuts_page(self, notebook):
        panel = wx.Panel(notebook)
        box = wx.BoxSizer(wx.VERTICAL)
        box.Add(wx.StaticText(panel, label="Atalhos. Marque um item para fazê-lo funcionar em todo o Windows:"), 0, wx.ALL, 5)
        self.shortcut_list = wx.CheckListBox(panel, choices=[])
        self.shortcut_list.Bind(wx.EVT_CHECKLISTBOX, self.on_toggle_global)
        box.Add(self.shortcut_list, 1, wx.EXPAND | wx.ALL, 5)
        row = wx.BoxSizer(wx.HORIZONTAL)
        change = wx.Button(panel, label="&Alterar atalho...")
        restore = wx.Button(panel, label="&Restaurar selecionado")
        restore_all = wx.Button(panel, label="Restaurar &todos")
        change.Bind(wx.EVT_BUTTON, self.on_change_shortcut)
        restore.Bind(wx.EVT_BUTTON, self.on_restore_shortcut)
        restore_all.Bind(wx.EVT_BUTTON, self.on_restore_all)
        row.Add(change, 0, wx.RIGHT, 5); row.Add(restore, 0, wx.RIGHT, 5); row.Add(restore_all)
        box.Add(row, 0, wx.ALL, 5)
        panel.SetSizer(box)
        self._refresh_shortcut_list(0)
        return panel

    def _refresh_shortcut_list(self, selected=-1):
        self.shortcut_list.Clear()
        for item in SHORTCUT_DEFINITIONS:
            self.shortcut_list.Append(f"{item.label}: {display_shortcut(self.shortcuts[item.action])}")
            self.shortcut_list.Check(self.shortcut_list.GetCount() - 1, item.action in self.global_shortcuts)
        if selected >= 0:
            self.shortcut_list.SetSelection(min(selected, self.shortcut_list.GetCount() - 1))

    def _selected_definition(self):
        index = self.shortcut_list.GetSelection()
        return (index, SHORTCUT_DEFINITIONS[index]) if index != wx.NOT_FOUND else (index, None)

    def on_change_shortcut(self, event):
        index, item = self._selected_definition()
        if item is None:
            wx.MessageBox("Selecione primeiro um comando.", "Atalhos", parent=self)
            return
        dialog = ShortcutCaptureDialog(self, item.label)
        try:
            if dialog.ShowModal() != wx.ID_OK:
                return
            duplicate = next((other.label for other in SHORTCUT_DEFINITIONS if other.action != item.action and self.shortcuts[other.action] == dialog.value), None)
            if duplicate:
                wx.MessageBox(f"Esse atalho já é usado por {duplicate}.", "Atalho duplicado", wx.OK | wx.ICON_WARNING, self)
                return
            self.shortcuts[item.action] = dialog.value
            if item.action in self.global_shortcuts and not can_be_global(dialog.value):
                self.global_shortcuts.discard(item.action)
            self._refresh_shortcut_list(index)
        finally:
            dialog.Destroy()

    def on_toggle_global(self, event):
        index = event.GetInt()
        item = SHORTCUT_DEFINITIONS[index]
        if self.shortcut_list.IsChecked(index) and not can_be_global(self.shortcuts[item.action]):
            self.shortcut_list.Check(index, False)
            wx.MessageBox("Para ser global, uma letra ou número precisa estar combinado com Ctrl, Alt ou Shift.",
                          "Atalho global", wx.OK | wx.ICON_INFORMATION, self)

    def on_restore_shortcut(self, event):
        index, item = self._selected_definition()
        if item:
            self.shortcuts[item.action] = DEFAULT_SHORTCUTS[item.action]
            self._refresh_shortcut_list(index)

    def on_restore_all(self, event):
        # BUG-14: Pede confirmação antes de apagar todos os atalhos customizados.
        # Para usuários cegos, atalhos memorizados são críticos; esta ação é
        # irreversível se o diálogo de configurações for salvo na sequência.
        result = wx.MessageBox(
            "Tem certeza que deseja restaurar todos os atalhos para o padrão de fábrica?\n"
            "Seus atalhos personalizados serão perdidos.",
            "Restaurar todos os atalhos",
            wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
            self,
        )
        if result != wx.YES:
            return
        self.shortcuts = dict(DEFAULT_SHORTCUTS)
        self.global_shortcuts = set(DEFAULT_GLOBAL_ACTIONS)
        self._refresh_shortcut_list(0)

    def on_browse(self, event):
        dialog = wx.DirDialog(self, "Escolha a pasta de destino dos vídeos", defaultPath=str(self.current_folder))
        try:
            if dialog.ShowModal() == wx.ID_OK:
                self.current_folder = Path(dialog.GetPath())
                self.folder_text.SetValue(str(self.current_folder))
        finally:
            dialog.Destroy()
        self.folder_text.SetFocus()

    def on_manual_update(self, event):
        frozen = getattr(sys, "frozen", False)
        exe_name = "yt-dlp.exe" if os.name == "nt" else "yt-dlp"
        exe_path = bundled_ytdlp_path(exe_name) if frozen else Path(__file__).resolve().parent.parent / exe_name
        if not exe_path.is_file():
            wx.MessageBox("O executável do motor de download não foi encontrado.", "Erro", wx.OK | wx.ICON_ERROR, self)
            return
        progress = wx.ProgressDialog("Atualizando motor", "Buscando atualizações...", parent=self, style=wx.PD_APP_MODAL | wx.PD_AUTO_HIDE)
        progress.Pulse()
        # BUG-13: Pulsa o diálogo de progresso periodicamente via Timer para
        # que o Windows não marque a janela como "Não respondendo" quando a
        # checagem do yt-dlp demora mais que alguns segundos.
        pulse_timer = wx.Timer(self)
        def _on_pulse(e):
            if progress and not progress.WasCancelled():
                progress.Pulse()
        self.Bind(wx.EVT_TIMER, _on_pulse, pulse_timer)
        pulse_timer.Start(300)
        def finish(message, error=False):
            pulse_timer.Stop()
            self.Unbind(wx.EVT_TIMER, handler=_on_pulse, source=pulse_timer)
            progress.Destroy()
            wx.MessageBox(message, "Erro" if error else "Atualização concluída", wx.OK | (wx.ICON_ERROR if error else wx.ICON_INFORMATION), self)
        def worker():
            try:
                output = update_ytdlp(exe_path)
                message = "O motor já está na versão mais recente." if "up to date" in output or "up-to-date" in output else "Motor de download atualizado com sucesso!"
                wx.CallAfter(finish, message)
            except Exception as exc:
                wx.CallAfter(finish, f"Erro ao executar atualizador: {exc}", True)
        threading.Thread(target=worker, daemon=True).start()

    def on_open_default_apps(self, event=None):
        self.GetParent().open_default_apps()

    def on_save(self, event):
        checked = {item.action for index, item in enumerate(SHORTCUT_DEFINITIONS) if self.shortcut_list.IsChecked(index)}
        try:
            if self.shortcuts != self._initial_shortcuts or checked != self._initial_global_shortcuts:
                save_shortcut_settings(self.shortcuts, checked)
            save_download_settings({
                "folder": str(self.current_folder),
                "check_ytdlp_updates": self.cb_auto_update.GetValue(),
                "avoid_real_minimize": self.cb_avoid_minimize.GetValue() if hasattr(self, "cb_avoid_minimize") else True,
                "interface_hidden": self.cb_interface_hidden.GetValue()
            }, path=self.settings_file)
            if hasattr(self, "browser_choice"):
                index = self.browser_choice.GetSelection()
                set_preferred_browser(self.browser_choice.GetString(index) if index > 0 else None)
        except Exception as exc:
            wx.MessageBox(f"Não foi possível salvar as configurações: {exc}", "Erro", wx.OK | wx.ICON_ERROR, self)
            return
        self.EndModal(wx.ID_OK)
