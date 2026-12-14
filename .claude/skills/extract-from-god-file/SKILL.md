---
name: extract-from-god-file
description: Como tirar lógica dos arquivos grandes do Accessible Reels (MainFrame em ui/app_frame.py e ui/web_scripts/tiktok.js) sem mudar comportamento. Use quando pedirem para extrair, dividir, encolher ou refatorar esses arquivos, ou quando um método estiver emaranhado demais para testar.
---

# Extrair dos arquivos grandes

`ui/app_frame.py` tem mais de 2400 linhas e uma classe, `MainFrame`, que faz
menus, comentários, pesquisa, biblioteca, chat ao vivo, hotkeys e atualização.
O caminho para encolhê-la já existe no projeto: **um mixin por responsabilidade**,
como `DownloadControlsMixin` (`ui/download_controls.py`) e `EmbeddedFocusMixin`
(`ui/webview_focus.py`).

Dois trabalhos:

1. **Extrair lógica para uma função pura** (o mais comum).
2. **Mover uma responsabilidade inteira para um mixin.**

## Trabalho 1 — função pura

Só vale se transformar um teste com stub em teste direto, ou tornar testável o
que não era. Modelo: `already_downloaded()` em `ui/download_controls.py` e as
funções de módulo no topo de `ui/app_frame.py` (`merge_search_results`,
`comment_details_text`): argumentos no lugar de `self`, sem wx, docstring curta
dizendo o porquê.

## Trabalho 2 — mixin

- Um arquivo `ui/<responsabilidade>.py` com `class <Nome>Mixin:`, acrescentado às
  bases de `MainFrame`.
- Mova métodos inteiros, com os comentários acima deles.
- O mixin não importa `ui.app_frame` (import circular). O que ele precisa de
  `MainFrame` chega por `self`.
- Dois mixins com o mesmo nome de método: vence o primeiro na ordem das bases,
  em silêncio. Confira com `Grep` antes de mover.
- Um `patch('ui.app_frame.<nome>')` em teste deixa de valer quando o método muda
  de módulo: o nome é procurado no módulo onde o método está definido. Atualize o
  alvo do `patch`.

## Procedimento

1. **Linha de base.** Rode os testes da área (trabalho 1) ou a suíte inteira
   (trabalho 2) e anote a contagem.
2. **Caracterize antes.** Um teste do comportamento de hoje, que passa antes e
   depois sem ser alterado (veja `write-test`).
3. **Uma responsabilidade por vez.**
4. **Mova ao pé da letra.** Sem renomear, reformatar ou consertar de passagem.
5. **Não deixe cópia.** O método antigo some ou vira uma chamada de uma linha.
6. **Acrescente o teste direto** que a extração tornou possível.
7. **Verifique.** Mesmos testes, mesma contagem mais os novos.

## O que não pode mudar

- O texto e a ordem dos anúncios (`self.status(...)`) e o foco (`accessible-ui`).
- A confirmação de curtir, favoritar, seguir e comentar.
- A lista `ACTIONS` e os limites de cliques por comando.
- O que vai para o log.

Se uma extração limpa parece exigir mudar um desses, pare: a extração está errada.

## `tiktok.js`

Os scripts são concatenados e injetados como texto (`scripts_for` em
`ui/webview_client.py`), sem módulos. Um helper compartilhado entre redes vai
para `transport.js`; um arquivo novo precisa entrar em `scripts_for` e é
conferido no build por `scripts/verify_web_scripts.py`.

## Encerrar

Informe as linhas antes e depois de cada arquivo tocado, a contagem de testes
inicial e final e o que passou a ser testável direto. Commit no padrão
`refactor(<área>): ...`, nunca junto com uma correção. Depois passe o diff ao
`code-reviewer`.
