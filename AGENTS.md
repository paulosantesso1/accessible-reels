# Accessible Reels

Este arquivo é a fonte única das regras do projeto, para qualquer assistente
(Claude Code, Cursor, Copilot, Codex). O `CLAUDE.md` apenas o importa e acrescenta
o que é específico do Claude Code. Regra nova vai aqui.

Aplicativo desktop para Windows (wxPython) que embute TikTok, Instagram Reels,
YouTube Shorts e Kwai em um WebView2 e os torna utilizáveis por teclado e pelo
leitor de telas NVDA. O Python injeta JavaScript na página; o script age no DOM
e devolve um resultado que o aplicativo anuncia.

## Comandos

Tudo roda no Windows, com o ambiente virtual do projeto.

```powershell
.\.venv\Scripts\python.exe main.py                                  # executar
.\.venv\Scripts\python.exe -m pytest tests                          # suíte completa (~9 min)
.\.venv\Scripts\python.exe -m pytest tests\test_kwai_dom.py         # um arquivo
.\.venv\Scripts\python.exe -m pytest tests -k "nome_do_teste"       # um teste
.\.venv\Scripts\python.exe -m playwright install chromium           # uma vez, para os testes de DOM
```

- A suíte completa é lenta. Durante o trabalho, rode só os arquivos afetados;
  rode tudo antes de dar a tarefa por concluída.
- O `pytest.ini` já passa `-q`. Para ver o resumo "N passed", use
  `-o addopts="-p no:cacheprovider"`.
- A mensagem `UnregisterClass failed` no fim da suíte é ruído do wxWidgets, não falha.
- Arquivos `tests/*_smoke.py` e `*_e2e_manual.py` são manuais; o pytest não os coleta.

## Arquitetura

Fluxo de um comando:

1. Atalho ou menu chama `MainFrame.dispatch(action)` em `ui/app_frame.py`.
2. `WebViewClient.execute()` em `ui/webview_client.py` valida a ação contra `ACTIONS`
   e executa `window.__accessibleRun(action, argument, token, platform)` na página.
3. O script da rede em `ui/web_scripts/<rede>.js` age no DOM e responde com um
   objeto `{ok, error, author, description, link, ...}`.
4. `MainFrame._result()` atualiza os campos e anuncia com `self.status()`.

| Caminho | Papel |
|---|---|
| `main.py`, `webview_runtime.py`, `app_version.py`, `app_logging.py` | Inicialização, runtime WebView2 fixo, versão, logs sanitizados |
| `ui/app_frame.py` | `MainFrame`: menus, comentários, pesquisa, biblioteca, chat ao vivo, hotkeys, atualização |
| `ui/webview_client.py`, `ui/webview_native.py`, `ui/webview_focus.py` | Ponte com a página: navegação, injeção, timeout, foco (F6) |
| `ui/web_scripts/` | `tiktok.js`, `instagram.js`, `youtube.js`, `kwai.js` e os compartilhados `transport.js`, `audio_guard.js`, `media_capture.js` |
| `ui/background_follow.py`, `ui/background_library.py` | Páginas ocultas: verificar "seguir", carregar curtidos e favoritos |
| `video_download.py`, `ui/browser_download.py`, `ui/download_controls.py`, `audio_extract.py` | Download pelo WebView, yt-dlp como alternativa, extração de M4A |
| `tiktok/`, `instagram/`, `youtube/`, `kwai/` | Normalização de resultados de pesquisa e validação de URLs |
| `link_router.py`, `updater.py`, `release_notes.py` | Handler de links e instância única, autoatualização, novidades |
| `ui/shortcuts.py`, `ui/settings_dialog.py`, `ui/nvda_announcer.py` | Atalhos configuráveis, configurações, fala |
| `installer/`, `scripts/`, `.github/workflows/` | Inno Setup, build, CI e release |

`SearchResult` e `VideoControlError` moram em `tiktok/` por herança histórica, mas
são usados por todas as redes.

## Regras do projeto

- **Acessibilidade primeiro.** Toda ação precisa de um caminho por teclado e de um
  anúncio do resultado, de sucesso ou de erro. Nunca mova o foco sem que o usuário
  tenha pedido. Rótulos não incluem o tipo do controle ("botão").
- **Nunca afirme o que a rede não confirmou.** Curtir, favoritar, seguir e comentar
  só são anunciados depois que a página ou a resposta do servidor confirma.
- **Texto da interface em português do Brasil.** Comentários de código em inglês,
  explicando o porquê, como no restante do repositório.
- **Privacidade nos logs.** Nada de cookies, tokens, parâmetros de URL, descrições
  ou comentários. Use `sanitize` de `app_logging.py`.
- **Reaproveite antes de criar.** Procure um helper existente (em `transport.js`,
  nos mixins de `ui/`, em `tiktok/search.py`) antes de escrever outro.
- **Ação nova** precisa entrar em `ACTIONS` (`ui/webview_client.py`); atalho novo,
  em `SHORTCUT_DEFINITIONS` (`ui/shortcuts.py`).
- **Seletores quebram.** Uma correção de DOM vem com um teste em
  `tests/test_<rede>_dom.py` que reproduz a estrutura nova da página com HTML fictício.
- Não edite `yt-dlp.exe`, `runtime/` nem `webview2-runtime.json` sem pedido explícito.
- `wxPython` fica fixado em `4.3.1`; o loader do WebView2 depende dessa versão.

## Git

- Branches: `tipo/assunto` (`fix/videos`, `feat/kwai`, `refactor/structure`).
- Commits em Conventional Commits, inglês, imperativo, minúsculo, sem ponto final,
  com escopo quando há área clara:
  `fix(tiktok): find the feed's new follow button`,
  `refactor(tiktok): reuse shared helpers`, `test: drop the check on Playwright internals`.
  Escopos em uso: `tiktok`, `instagram`, `youtube`, `kwai`, `comments`, `search`,
  `login`, `window`.
- Um commit por mudança lógica. Correção e refatoração não se misturam.
- Integração na `main` com merge commit (`git merge --no-ff`), não squash.
- Commit e push só quando pedido.

## Release

Siga o roteiro de `.claude/skills/release/SKILL.md` (no Claude Code, `/release`). Em resumo: `APP_VERSION` em `app_version.py`, uma seção
`## X.Y.Z — AAAA-MM-DD` no topo do `CHANGELOG.md` (o aplicativo falha ao abrir as
novidades se a versão atual não estiver lá) e a tag `vX.Y.Z`, que dispara
`.github/workflows/release-windows.yml`.

## Se a sua ferramenta não carrega `.claude/` sozinha

Skills e agentes são arquivos Markdown comuns. Leia o que servir à tarefa antes
de começar:

| Tarefa | Leia |
|---|---|
| Mexer em interface, fala, foco ou atalho | [.claude/skills/accessible-ui/SKILL.md](.claude/skills/accessible-ui/SKILL.md) e [standards.md](.claude/skills/accessible-ui/standards.md) (WCAG 2.2, NVDA, wxPython) |
| Escrever ou estender um teste | [.claude/skills/write-test/SKILL.md](.claude/skills/write-test/SKILL.md) |
| Extrair código de `ui/app_frame.py` ou `tiktok.js` | [.claude/skills/extract-from-god-file/SKILL.md](.claude/skills/extract-from-god-file/SKILL.md) |
| Algo parou de funcionar numa rede | [.claude/skills/platform-regression/SKILL.md](.claude/skills/platform-regression/SKILL.md) |
| Preparar uma versão | [.claude/skills/release/SKILL.md](.claude/skills/release/SKILL.md) |
| Implementar, refatorar ou revisar | Os roteiros em [.claude/agents/](.claude/agents/) |

Antes de propor a mesclagem de uma mudança, siga o roteiro de
[.claude/agents/code-reviewer.md](.claude/agents/code-reviewer.md); se a interface
mudou, também o de
[.claude/agents/accessibility-reviewer.md](.claude/agents/accessibility-reviewer.md).
