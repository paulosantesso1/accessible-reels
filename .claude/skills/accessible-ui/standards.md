# Normas e documentação de referência

Fatos conferidos nas fontes oficiais em 2026-12-14. Cada item traz a fonte; ao
citar um critério numa revisão, use o número e o nome exatos daqui. Se precisar
de algo que não está nesta página, consulte a fonte em vez de responder de memória.

## WCAG 2.2 — o que se aplica a este aplicativo

Fonte: <https://www.w3.org/TR/WCAG22/> (Recomendação W3C, 12 de dezembro de 2024).

O Accessible Reels não é uma página web. A aplicação da WCAG a software vem do
**WCAG2ICT** (<https://www.w3.org/TR/wcag2ict-22/>, Nota do W3C de 11 de dezembro
de 2025, orientação informativa, não norma): onde a WCAG diz "página web", leia
"software"; onde diz "agente de usuário", leia "serviços de acessibilidade da
plataforma" (no Windows, MSAA e UI Automation).

| Critério | Nível | O que exige | Onde pega neste projeto |
|---|---|---|---|
| 1.3.1 Info and Relationships | A | Estrutura e relações visíveis também disponíveis por programa | Rótulo ligado ao campo; itens de lista com autor e descrição |
| 1.4.2 Audio Control | A | Áudio que toca sozinho por mais de 3 s pode ser pausado, parado ou ter volume próprio | O vídeo fala por cima do NVDA: pausa, mudo e volume do app precisam sempre funcionar |
| 2.1.1 Keyboard | A | Toda função operável por teclado | Qualquer ação nova, inclusive as da página embutida |
| 2.1.2 No Keyboard Trap | A | O foco sempre consegue sair pelo teclado | WebView2: F6 tem de devolver o foco aos controles |
| 2.1.4 Character Key Shortcuts | A | Atalho de uma tecla só (letra, número, símbolo) pode ser desligado, remapeado ou vale só com foco no componente | Atalhos sem modificador; a tela de Atalhos (F2) é o remapeamento |
| 2.2.1 Timing Adjustable | A | Limite de tempo pode ser desligado, ajustado ou estendido | Tempo esgotado de comando: avisar e deixar repetir |
| 2.4.3 Focus Order | A | Ordem de foco preserva sentido e operação | Ordem de Tab de janelas e diálogos |
| 2.4.6 Headings and Labels | AA | Rótulos descrevem o propósito | Nomes de botões, campos e itens de menu |
| 2.4.7 Focus Visible | AA | Indicador de foco visível | Usuários com baixa visão; não esconder o foco nativo |
| 3.2.1 On Focus | A | Receber foco não muda o contexto | Focar um item não abre vídeo nem troca de painel |
| 3.2.2 On Input | A | Mudar um valor não muda o contexto sem aviso | Seleção em lista ou caixa não navega sozinha |
| 3.3.1 Error Identification | A | Erro identificado e descrito em texto | Toda falha de comando vira mensagem anunciada |
| 3.3.2 Labels or Instructions | A | Rótulo ou instrução onde há entrada do usuário | Campos de pesquisa, comentário, link |
| 3.3.3 Error Suggestion | AA | Sugerir a correção quando conhecida | "Faça login com F6", "Use até 300 caracteres" |
| 4.1.2 Name, Role, Value | A | Nome, função e estado expostos por programa | Controles wx padrão; nada desenhado à mão |
| 4.1.3 Status Messages | AA | Mensagem de status chega à tecnologia assistiva sem mover o foco | `MainFrame.status()` |

Sobre 4.1.2, o WCAG2ICT observa que o critério pesa sobre quem cria componentes
de interface próprios e que usar os serviços de acessibilidade da plataforma é a
boa prática. Por isso a regra aqui é: controles padrão do wx.

## NVDA

Fontes: Guia do Usuário (<https://download.nvaccess.org/documentation/userGuide.html>),
Guia do Desenvolvedor (<https://download.nvaccess.org/documentation/developerGuide.html>),
Controller Client (<https://github.com/nvaccess/nvda/blob/master/extras/controllerClient/readme.md>).

- **O que o NVDA anuncia ao focar um controle:** nome, tipo, valor, estado,
  descrição, tecla de atalho e posição. Cada um vem da API de acessibilidade, não
  do texto desenhado na tela.
- **De onde ele lê:** MSAA (IAccessible), IAccessible2 e UI Automation.
- **O usuário controla o detalhamento.** "Report Object Shortcut Keys" e "Report
  Object descriptions" podem estar desligados. Não dependa da descrição nem do
  atalho para passar informação essencial: ela vai no nome ou no valor.
- **Controller Client** (`nvdaControllerClient`): permite ao aplicativo falar ou
  enviar braille pelo NVDA. Toda função devolve 0 em sucesso. Este projeto usa
  `nvdaController_testIfRunning` e `nvdaController_speakText` como segundo caminho.
  A documentação pede que o aplicativo não fale informação com o Windows bloqueado
  ou em tela segura.
- A fala direta é complemento. O estado precisa também estar num controle que o
  usuário consiga reler (o campo de status, a caixa de detalhes).

## wxPython

Fontes: <https://docs.wxpython.org/wx.Window.html>, <https://docs.wxpython.org/wx.Accessible.html>.

- `wx.Window.SetName()` define o nome da janela; é o que `ShortcutAccessible`
  devolve como nome acessível. `SetLabel()` define o rótulo visível.
- `wx.Accessible` só existe no Windows e só cobre MSAA. Deriva-se a classe,
  implementa-se o necessário (`GetName`, `GetRole`, `GetState`, `GetValue`,
  `GetDescription`, `GetKeyboardShortcut`, `GetHelpText`...) e associa-se com
  `wx.Window.SetAccessible()`. Devolver `wx.ACC_NOT_IMPLEMENTED` deixa o sistema
  responder com o padrão.
- Ordem de Tab: `MoveAfterInTabOrder()` e `MoveBeforeInTabOrder()`. Por padrão a
  ordem é a de criação dos controles.
- `&` no rótulo marca a letra de acesso (Alt+letra); um `&` literal se escreve `&&`.
- Convenção do Windows, não conferida na documentação do wx: um `wx.StaticText`
  criado imediatamente antes de um campo costuma servir de nome para ele. Não
  conte com isso; chame `SetName()` e confirme com o NVDA.

## UI Automation — notificações

Fonte: <https://learn.microsoft.com/en-us/windows/win32/api/uiautomationcoreapi/nf-uiautomationcoreapi-uiaraisenotificationevent>.

`UiaRaiseNotificationEvent(provider, notificationKind, notificationProcessing, displayString, activityId)`,
a partir do Windows 10 versão 1709.

- `NotificationKind`: `ItemAdded` 0, `ItemRemoved` 1, `ActionCompleted` 2,
  `ActionAborted` 3, `Other` 4.
- `NotificationProcessing`: `ImportantAll` 0, `ImportantMostRecent` 1, `All` 2,
  `MostRecent` 3, `CurrentThenMostRecent` 4.

`raise_uia_notification` em `ui/nvda_announcer.py` usa `ActionCompleted` com
`ImportantMostRecent`: uma mensagem nova substitui a anterior ainda não falada.
