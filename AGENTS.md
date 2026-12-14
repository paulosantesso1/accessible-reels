# AGENTS.md

**As orientações para trabalhar neste repositório estão em [CLAUDE.md](CLAUDE.md).
Abra e leia esse arquivo antes de qualquer outra coisa.** Nada ali é exclusivo do
Claude: são as regras que valem para qualquer tarefa e qualquer assistente (o
fluxo de um comando entre o Python e a página, acessibilidade primeiro, nunca
anunciar o que a rede não confirmou, privacidade nos logs, como rodar os testes e
o padrão de branches e commits).

O conteúdo não é repetido aqui de propósito. Uma cópia só concorda com o original
até a próxima edição; depois vira uma segunda descrição, errada, do mesmo código.
Um documento, um lugar para atualizar. Se algo precisa ser dito, diga no `CLAUDE.md`.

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
