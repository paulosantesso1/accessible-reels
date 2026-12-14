---
name: accessible-ui
description: Como construir ou alterar a interface do Accessible Reels sem quebrar o leitor de telas. Use em qualquer edição de ui/*.py que acrescente um controle, mude uma lista, anuncie algo, mexa em foco ou ligue um atalho, e em mudanças nos scripts de ui/web_scripts que alterem o que o usuário ouve.
---

# Interface acessível

Quem usa o aplicativo opera tudo pelo NVDA e pelo teclado. Uma mudança que fica
boa na tela e muda para o leitor de telas está quebrada.

As normas por trás de cada regra (WCAG 2.2, NVDA, wxPython, UI Automation), com
número de critério e fonte, estão em [standards.md](standards.md). Leia antes de
decidir algo que esta página não cobre e cite o critério ao justificar.

## Só controles padrão do wx

`wx.Button`, `wx.TextCtrl`, `wx.ListBox`, `wx.ListCtrl`, `wx.CheckBox`,
`wx.Choice`, menus e diálogos padrão. Nunca um controle desenhado à mão: ele não
expõe nome, função nem estado (WCAG 4.1.2).

## Nome, função, atalho

- Todo controle interativo tem nome: rótulo visível ou `SetName()`. O nome diz o
  propósito e não repete o tipo ("Curtir ou descurtir", não "Botão curtir").
- O atalho é exposto separado do nome, com o helper que já existe:

  ```python
  from ui.shortcuts import set_shortcut
  set_shortcut(button, action='toggle_like')   # atalho configurável da ação
  set_shortcut(button)                          # letra de acesso do rótulo (&)
  ```

- Informação essencial vai no nome ou no valor. Descrição e atalho podem estar
  desligados nas configurações do NVDA.

## Toda fala passa por `MainFrame.status()`

```python
self.status('Vídeo pausado.')
```

`status()` atualiza a barra e o campo de status (relíveis depois) e fala pelo
caminho disponível: accessible_output2, Controller Client do NVDA ou notificação
UI Automation. Não chame `speak_with_nvda` nem `raise_uia_notification` direto de
outro lugar (WCAG 4.1.3).

- Toda ação termina num anúncio: sucesso, erro e tempo esgotado.
- O erro diz o que aconteceu e o que fazer ("Faça login com F6"), não o nome
  técnico da falha (WCAG 3.3.1, 3.3.3).
- Nunca anuncie o que a rede não confirmou.
- Progresso frequente (percentual de download) vai só para a barra de status.
- Resultado de uma rede que não é a ativa não é falado.

## Foco

- Não mova o foco sem pedido do usuário; receber foco ou mudar seleção não troca
  de tela nem abre vídeo (WCAG 3.2.1, 3.2.2).
- Diálogo abre com foco num controle útil e devolve o foco a quem o abriu.
- A ordem de Tab segue a ordem lógica; por padrão, é a ordem de criação.
- O WebView2 não pode prender o foco: F6 sempre volta aos controles (WCAG 2.1.2).
- Ao atualizar uma lista, preserve o item selecionado e não a reconstrua inteira
  sem necessidade: cada reconstrução faz o NVDA reler o item em foco.

## Atalhos

- Atalho novo entra em `SHORTCUT_DEFINITIONS` (`ui/shortcuts.py`); assim aparece
  na tela de Atalhos (F2), pode ser trocado e é checado contra duplicatas.
- Prefira combinações com modificador. Tecla única só com foco no componente ou
  com como desligar/remapear (WCAG 2.1.4).
- Não intercepte teclas enquanto o usuário digita em campo de comentário ou pesquisa.

## Áudio

O som do vídeo compete com a voz do leitor de telas. Pausar, silenciar e mudar o
volume têm de funcionar em qualquer estado, inclusive durante um carregamento, e
trocar de rede pausa a anterior (WCAG 1.4.2).

## Verificar

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_shortcuts.py tests\test_nvda_announcer.py tests\test_webview_focus.py tests\test_settings_dialog.py -o addopts="-p no:cacheprovider"
```

Testes automatizados não provam a leitura. Diga sempre o que precisa de
confirmação manual com o NVDA.
