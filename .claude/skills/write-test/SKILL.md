---
name: write-test
description: Como escrever um teste no estilo que o Accessible Reels já usa. Use sempre que uma mudança acrescentar ou corrigir comportamento (o teste entra na mesma mudança) ou quando um teste existente precisar ser estendido. Cobre os três tipos de teste do projeto - lógica pura, script de página com Playwright e método de MainFrame contra um stub.
---

# Escrever um teste

`MainFrame` é um `wx.Frame`: não dá para instanciar num teste. Escolha a rota pelo
que está sendo testado.

## Teste comportamento, não texto de código

Chame o código e verifique o que ele devolve ou faz. Não escreva teste que lê um
arquivo-fonte e procura uma string: quebra a cada refatoração e não prova nada.

## Rota 1 — lógica pura (prefira)

Função de módulo, sem `self` e sem wx, testada direto. Exemplos:
`tests/test_search.py`, `tests/test_video_link.py`, `tests/test_audio_extract.py`.
Se a lógica está presa num método de `MainFrame`, veja `extract-from-god-file`.

## Rota 2 — script de página, com Playwright

Para `ui/web_scripts/*.js`. Modelo: `tests/test_kwai_dom.py`.

1. Fixtures `browser` (escopo de módulo, Chromium headless) e `page`.
2. Sirva HTML fictício com a estrutura da página (`page.route(...)` ou
   `page.set_content(...)`). Nunca a página real, nunca uma conta.
3. Instale um `window.__accessibleTransport` falso e carregue o script com
   `page.add_script_tag(content=...)`.
4. Envie o comando e compare o objeto de resposta inteiro:

   ```python
   assert command(page, 'toggle') == {'ok': True, 'paused': False}
   ```

5. Um seletor novo ganha um teste com a estrutura nova **e** mantém o da antiga,
   se a rede ainda serve as duas.

## Rota 3 — método real contra um stub

Para o que precisa ficar na classe. O método é chamado sem instância, com um
`SimpleNamespace` que carrega só o que ele toca:

```python
from types import SimpleNamespace
from unittest.mock import Mock
from ui.app_frame import MainFrame

frame = SimpleNamespace(platform_data={'Kwai': {}}, _active_name='Kwai',
                        status=Mock(), _platform_error=Mock())
MainFrame._result(frame, 'Kwai', 'toggle_playback', None, {'ok': True, 'paused': True})
assert frame.status.call_args.args[0] == 'Vídeo pausado.'
```

Para `WebViewClient`, a `view` é um `Mock` (veja `make_client` em
`tests/test_webview_client.py`); `webview_native.evaluate` é trocado com `patch`
e o callback é chamado à mão para simular a resposta da página.

Verifique a mensagem anunciada, não só que `status` foi chamado: o texto é o que
o usuário ouve.

## Não espere tempo real

Um teste que dorme até um tempo esgotar custa segundos à suíte inteira, que já
leva nove minutos. Troque `wx.CallLater` por um falso ou chame o callback direto.

## Nomes e execução

- Arquivo `tests/test_<assunto>.py`; função `test_<o que deve acontecer>`, em
  inglês, descrevendo o comportamento (`test_toggle_reports_the_real_paused_state`).
- Sem `conftest.py`: cada arquivo declara suas fixtures.
- `*_smoke.py` e `*_e2e_manual.py` são manuais e não são coletados.

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_<assunto>.py -o addopts="-p no:cacheprovider"
```

Rode os arquivos do que mudou; a suíte inteira, uma vez, antes de encerrar.
