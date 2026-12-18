# Accessible Reels

Aplicativo desktop para Windows que abre TikTok, Instagram Reels, YouTube Shorts e
Kwai dentro da própria janela (Microsoft Edge WebView2) e os torna utilizáveis pelo
teclado e pelo leitor de telas NVDA. A interface é nativa (wxPython); cada comando
age na página da rede e o resultado é anunciado.

## Requisitos

- Windows 10 ou 11;
- para executar pelo código: Python 3.13 ou mais recente.

O instalador já inclui o runtime do WebView2; não é preciso instalar nada além dele.

## Instalação pelo código

No PowerShell, dentro da pasta do projeto:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
```

O Chromium do Playwright só é usado pelos testes de DOM, não pelo aplicativo.

## Execução

```powershell
.\.venv\Scripts\python.exe main.py
```

## Como usar

### Menu inicial

O aplicativo abre no **Menu inicial**, uma lista com TikTok, Instagram, YouTube
Shorts, Kwai, Abrir link, Configurações, Ajuda de atalhos e Sair. Cada rede diz se
já está aberta nesta sessão. Setas escolhem e **Enter** aciona. **Ctrl+1** a
**Ctrl+4** abrem as redes de qualquer lugar; pressionados de novo com a rede aberta,
recarregam o feed. **Alt+M** volta ao menu inicial.

O login é feito na própria página: **F6** alterna entre a página e os controles do
aplicativo. A sessão fica salva em `%LOCALAPPDATA%\Accessible Reels\webview_profile`
e é reaproveitada na próxima abertura. O aplicativo não afirma que você está logado;
a rede pode pedir login de novo a qualquer momento.

### Player

No topo ficam as guias **Feed inicial**, **Vídeos curtidos** e **Vídeos favoritos**.
Abaixo delas, de cima para baixo: Voltar, Pesquisar, Ocultar interface, a descrição
e o autor do vídeo (como links), Vídeo anterior, Pausar ou reproduzir, Próximo
vídeo, Volume, Progresso e o botão **Ações**, que abre um menu com Curtir,
Comentários, Baixar vídeo, Salvar, Compartilhar e, no TikTok, Seguir. Tab e as setas
para cima e para baixo andam entre os controles; cada botão diz o atalho que faz a
mesma coisa.

**Alt+O** oculta a interface, deixando só a página e os atalhos; pressione de novo
para mostrá-la. **Ctrl+Home** e **Ctrl+End** levam ao primeiro e ao último controle
da tela.

### Pesquisa e listas

**Alt+E** abre a pesquisa. Digite e pressione **Enter**: a lista abre com os
primeiros resultados e o restante entra sozinho no fim, sem mover o foco.
**Carregar mais resultados** traz mais. **Enter** abre o vídeo; **Alt+Seta para
baixo/cima** passa para o próximo ou o anterior da lista; **Ctrl+R** ou **Esc**
voltam a ela.

**Alt+Shift+L** lista os vídeos que você curtiu (TikTok e YouTube Shorts) e
**Alt+Shift+F** os favoritos (só TikTok), também pelas guias do Player. O Instagram
e o Kwai não oferecem essas listas. Se a lista vier vazia, ela pode estar privada
nas configurações da rede ou o login pode ter expirado.

### Comentários

**Alt+Shift+C** abre os comentários do vídeo atual. A caixa **Ordenar** reorganiza
a lista (ordem da rede, mais recentes, mais antigos, mais curtidos) com os dados que
a rede mostrou. **Alt+V** escreve um comentário no vídeo atual e, na lista,
**Ctrl+R** responde ao comentário selecionado. **Esc** volta ao Player. O Kwai não
mostra comentários no site.

### Live do TikTok

Numa live, **Alt+Shift+T** ativa ou desativa a leitura do chat e **Alt+Shift+U** lê
as mensagens recentes. As duas funções também aparecem no menu **Ações**.

### Downloads

**Ctrl+B** baixa o vídeo atual em MP4 (na lista, o resultado selecionado) e
**Ctrl+Shift+B** só o áudio, em M4A, sem reconversão. A janela **Salvar como**
sugere a última pasta usada. **Ctrl+Shift+L** baixa todos os vídeos da lista na
tela, um por vez, pulando os que já estão na pasta; pressione de novo para cancelar.

O download tenta primeiro transferir o arquivo pela sessão aberta no WebView2 e usa
o yt-dlp como alternativa. Início, conclusão e erros são anunciados; o andamento
fica na barra de status.

### Configurações

**F2** abre as configurações, com as guias Geral, Janela e Atalhos. Em **Atalhos**,
qualquer comando pode ganhar outra tecla, e marcar um item faz o atalho funcionar
em todo o Windows. Combinações repetidas são recusadas.

### Teclas de mídia e botões do fone

As teclas de mídia funcionam em todo o Windows, com o aplicativo em segundo plano:
**próxima faixa** passa para o próximo vídeo, **faixa anterior** volta e
**reproduzir/pausar** pausa ou retoma. A maioria dos fones sem fio envia as mesmas
teclas. Já vêm ligadas; em **F2, Atalhos**, é possível desmarcar cada uma ou trocar
a tecla. Fones que só falam com o controle de mídia do Windows, sem enviar teclas,
não são atendidos.

Por uma limitação do WebView2, minimizar de verdade trava comandos como trocar de
vídeo até a janela voltar. Por isso, minimizar leva a janela para fora da tela; o
ícone na barra de tarefas a traz de volta. Em Configurações, guia **Janela**, dá
para voltar à minimização padrão do Windows. **Windows+M** não pausa o vídeo.

### Abrir links do WhatsApp direto no aplicativo

Em Configurações, guia **Janela**, use **Definir como aplicativo padrão para links
de vídeo...** e escolha Accessible Reels para HTTP e HTTPS em Aplicativos padrão.
Links de vídeo do TikTok, Reels, Shorts e Kwai passam a abrir na janela já aberta;
qualquer outro link segue para o navegador que era o padrão antes. Ao desinstalar,
o registro é removido.

## Atalhos

A lista abaixo traz os padrões. **F1** mostra a lista com os atalhos em uso, e
cada item dos menus mostra o seu.

| Atalho | Comando |
|---|---|
| F1 | Mostrar ajuda de atalhos |
| F2 | Abrir configurações |
| F5 | Atualizar informações do vídeo |
| F6 | Alternar entre aplicativo e página |
| F10 | Abrir a barra de menus |
| Alt+O | Ocultar ou mostrar a interface |
| Alt+M | Voltar ao menu inicial |
| Alt+F12 | Copiar diagnóstico |
| Ctrl+1 a Ctrl+4 | Abrir TikTok, Instagram, YouTube Shorts ou Kwai (de novo: recarregar o feed) |
| Ctrl+O | Abrir link |
| Ctrl+B | Baixar vídeo |
| Ctrl+Shift+B | Baixar áudio |
| Ctrl+Shift+L | Baixar todos os vídeos da lista |
| Alt+Shift+L | Vídeos curtidos |
| Alt+Shift+F | Vídeos favoritos (TikTok) |
| Ctrl+R | Voltar aos resultados; na lista de comentários, responder ao selecionado |
| Ctrl+Home / Ctrl+End | Ir para o início ou o final da interface |
| Alt+Seta para baixo / cima | Próximo vídeo / vídeo anterior |
| Alt+P | Reproduzir ou pausar |
| Alt+Shift+Seta para esquerda / direita | Voltar / avançar 15 segundos |
| Alt+Seta para esquerda / direita | Voltar / avançar 30 segundos |
| Alt+Shift+Seta para cima / baixo | Aumentar / diminuir volume |
| Shift+< / Shift+> | Diminuir / aumentar velocidade |
| Alt+Shift+M | Ativar ou desativar som |
| Alt+A | Ler autor |
| Alt+D | Ler descrição |
| Alt+G | Ler se você segue o autor |
| Alt+C | Copiar link |
| Alt+Shift+C | Abrir comentários |
| Alt+V | Escrever comentário no vídeo atual |
| Alt+L | Curtir ou descurtir |
| Alt+F | Favoritar ou desfavoritar (no Instagram: salvar) |
| Alt+Shift+N | Não tenho interesse |
| Alt+Shift+P | Abrir perfil do autor |
| Alt+E | Pesquisar |
| Alt+R | Ativar ou desativar rolagem automática |
| Alt+Shift+T | Ativar ou desativar leitura do chat da live |
| Alt+Shift+U | Ler mensagens recentes do chat da live |
| Alt+S | Sair |
| Esc | Voltar ao Player, à lista de onde o vídeo veio ou, sem rede aberta, ao menu inicial |

Uma função que a rede não oferece (por exemplo, curtir no Kwai) é recusada com uma
mensagem que explica o motivo.

## Novidades e histórico de versões

Na primeira abertura de cada versão, o aplicativo mostra **Novidades e histórico**.
Para ver de novo, abra **Ajuda, Novidades e histórico de versões**.

## Logs para suporte

O aplicativo registra inicialização, comandos e falhas em
`%LOCALAPPDATA%\Accessible Reels\logs\accessible-reels.log`. Em **Ajuda, Abrir
pasta de logs para suporte**, envie esse arquivo quando o suporte pedir. Os arquivos
são rotativos (até quatro de 1 MB) e não registram cookies, tokens, parâmetros de
URL, descrições nem comentários.

## Privacidade

O login das redes fica no perfil do WebView2, no seu computador, fora da pasta do
projeto. O aplicativo não registra cookies, tokens nem senhas.

## Runtime do WebView2 e build

`webview2-runtime.json` fixa a versão, a arquitetura x64, a URL oficial e o SHA256
do pacote Fixed Version. O instalador inclui esse runtime, que funciona offline e não
altera o WebView2 do Windows; o aplicativo instalado usa a pasta `runtime/` ao lado
do executável. Pelo código, sem essa pasta, usa o runtime do sistema. Se houver
falha, use **Ajuda, Verificar runtime incluído...** e consulte os logs.

Para atualizar o runtime, baixe o pacote oficial, confira a assinatura e atualize os
campos do JSON juntos. O build confere hash, assinatura, versão e arquitetura, e
para em qualquer divergência. O cache local fica em `.runtime-cache/webview2.cab`.

Execute `scripts/build_windows_release.ps1`; o resultado é
`dist/Accessible-Reels-Setup.exe`. A primeira geração precisa de internet. Antes de
compilar o instalador, o build executa `"Accessible Reels.exe" --check-runtime`,
que carrega uma página local num perfil temporário e retorna 0 no sucesso. O
wxPython fica fixado em `4.3.1`, a versão que o loader do WebView2 espera.

## Testes

Os testes usam HTML fictício e objetos simulados; não acessam a internet nem contas.

```powershell
.\.venv\Scripts\python.exe -m pytest tests
```

Os arquivos `tests/*_smoke.py` e `*_e2e_manual.py` são manuais e abrem janelas
reais. A leitura pelo NVDA e o comportamento nas páginas reais precisam de
conferência manual; mudanças nos sites podem exigir novos seletores.

Para contribuir, leia o [AGENTS.md](AGENTS.md).
