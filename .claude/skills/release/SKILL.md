---
name: release
description: Prepara uma nova versão do Accessible Reels (APP_VERSION, CHANGELOG e teste de versão) seguindo o fluxo do projeto. Use quando o usuário pedir para preparar, fechar ou publicar a versão X.Y.Z.
disable-model-invocation: true
argument-hint: "[versão, ex.: 1.3.3]"
---

# Preparar uma versão

Versão pedida: `$ARGUMENTS`. Se vier vazia, leia `APP_VERSION` em `app_version.py`,
proponha o próximo patch e confirme com o usuário antes de continuar.

## 1. Levantar o que mudou

```powershell
git fetch origin
git log --oneline "v<versão anterior>..origin/main"
```

Trabalhe a partir da `main` atualizada. Se a tag anterior não existir localmente,
use o commit `release:` anterior como base. Ignore commits `test`, `ci`, `chore` e
`refactor` que não mudam nada para o usuário.

## 2. Editar três arquivos

1. `app_version.py`: `APP_VERSION = "X.Y.Z"`.
2. `CHANGELOG.md`: uma seção nova no topo, logo abaixo do título:

   ```markdown
   ## X.Y.Z — AAAA-MM-DD

   - TikTok: o que mudou, do ponto de vista de quem usa.
   ```

   - Cabeçalho exatamente nesse formato. `release_notes.py` procura
     `## X.Y.Z` e o aplicativo falha ao abrir as novidades se não achar.
   - Em português do Brasil, um item por mudança, começando pela rede ou área
     (`TikTok:`, `Instagram:`, `Kwai:`, `Downloads:`).
   - Descreva o efeito para o usuário e, quando ajudar, o defeito anterior. Nada
     de nomes de função, seletor ou arquivo: esse texto é lido em voz alta pelo NVDA.
3. `tests/test_release_version.py`: em
   `test_build_rejects_a_different_installer_version`, troque a versão anterior
   pela nova na lista de `requested`.

## 3. Validar

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_release_version.py tests\test_release_notes.py tests\test_release_packaging.py tests\test_updater.py -o addopts="-p no:cacheprovider"
```

Depois rode a suíte completa (use o subagente `test-runner`). Não siga com falhas.

## 4. Commit, tag e publicação

Mostre o diff e peça confirmação antes de cada passo abaixo; nenhum deles é
automático.

1. Commit no padrão do histórico: `release: preparar versao X.Y.Z`.
2. Depois que o commit estiver na `main` do `origin`: `git tag vX.Y.Z` e
   `git push origin vX.Y.Z`. A tag dispara `release-windows.yml`, que confere a
   tag contra `APP_VERSION`, roda a suíte, gera o instalador e publica a release.
3. Acompanhe o workflow e relate o resultado.

Uma tag publicada não se desfaz sem efeito nos usuários (o atualizador lê as
releases do GitHub). Confirme a versão e o changelog antes de criá-la.
