---
name: platform-regression
description: Roteiro para investigar e corrigir uma função que parou de funcionar em uma rede (TikTok, Instagram, YouTube Shorts ou Kwai) depois que o site mudou. Use quando o relato for do tipo "curtir parou no TikTok", "a descrição do Instagram vem vazia", "próximo vídeo trava no Kwai".
argument-hint: "[rede] [o que parou de funcionar]"
---

# Regressão em uma rede

Relato: `$ARGUMENTS`

## 1. Entender o sintoma

- Identifique a rede e a ação do aplicativo (nome em `ACTIONS`, em
  `ui/webview_client.py`). Se o relato for vago, pergunte o que o NVDA anunciou.
- Peça, se houver, o trecho do log em
  `%LOCALAPPDATA%\Accessible Reels\logs\accessible-reels.log`. Procure
  `Command failed: platform=... action=...` e `WebView command timed out`.
- Classifique: a página não achou o elemento (seletor), agiu no vídeo errado,
  não confirmou a ação, ou esgotou o tempo.

## 2. Reproduzir sem a internet

Você não tem a página real. Peça ao usuário o HTML do trecho afetado (copiado das
ferramentas de desenvolvedor de um navegador) ou a descrição da estrutura nova. Com isso, delegue ao
subagente `platform-script-fixer`, passando a rede, a ação, o sintoma, o log e o
HTML. Ele escreve o teste que falha e faz a correção.

Sem nenhuma evidência da estrutura atual, não chute seletores: diga o que falta.

## 3. Conferir o lado Python

Se o script passou a devolver um campo ou erro diferente, veja se
`MainFrame._result` e `MainFrame.dispatch` (`ui/app_frame.py`) o tratam e se a
mensagem anunciada diz ao usuário o que fazer.

## 4. Validar

- Testes da rede e de fluxo afetados; depois a suíte completa pelo subagente
  `test-runner`.
- Se a mudança altera o que é anunciado ou o foco, passe pelo subagente
  `accessibility-reviewer`.
- Diga ao usuário o que precisa de confirmação manual na página real, com o NVDA.

## 5. Encerrar

- Proponha o commit `fix(<rede>): <o que passou a funcionar>` em inglês, no
  imperativo. Faça o commit só quando pedido.
- Sugira a linha do `CHANGELOG.md` para a próxima versão, em português, do ponto
  de vista de quem usa.
