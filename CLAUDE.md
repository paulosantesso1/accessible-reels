@AGENTS.md

# Claude Code

As regras do projeto estão em `AGENTS.md`, importado acima. Aqui fica só o que é
específico do Claude Code.

## Agentes e skills

Tudo roda localmente, com o Claude Code de quem contribui; não há chave de API
nem workflow do Claude no GitHub.

| Nome | Tipo | Para quê |
|---|---|---|
| `implementer` | subagente | Implementar uma funcionalidade ou correção nas convenções do projeto |
| `refactor-extractor` | subagente | Uma extração por vez dos arquivos grandes, sem mudar comportamento |
| `code-reviewer` | subagente | Revisar um PR ou uma branch antes de mesclar |
| `accessibility-reviewer` | subagente | Revisar interface contra a WCAG 2.2 e a documentação do NVDA e do wxPython |
| `platform-script-fixer` | subagente | Corrigir os scripts das redes quando o DOM muda |
| `test-runner` | subagente | Rodar a suíte e resumir as falhas |
| `accessible-ui` | skill | Regras de interface, fala, foco e atalhos; as normas estão em `standards.md` |
| `write-test` | skill | Os três tipos de teste do projeto |
| `extract-from-god-file` | skill | Como encolher `ui/app_frame.py` e `tiktok.js` |
| `/platform-regression` | skill | Roteiro para "parou de funcionar na rede X" |
| `/release` | skill | Preparar uma versão |

Skills carregam sozinhas quando a tarefa bate com a descrição; agentes se chamam
pelo nome ("use o code-reviewer para revisar esta branch"). Um agente não vê a
conversa: passe o contexto no pedido. Antes de mesclar um PR, peça a revisão ao
`code-reviewer`.
