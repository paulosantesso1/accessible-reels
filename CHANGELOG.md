# Histórico de versões

## 1.4.0 — 2026-12-25

- Menu inicial: o aplicativo agora abre em uma lista com as quatro redes, Abrir
  link, Configurações, Ajuda de atalhos e Sair. Use as setas e Enter. Alt+M volta
  a esse menu e fecha as redes abertas; se um comentário estiver sendo publicado
  ou um download ainda depender da página, o aplicativo pede para aguardar.
- Player: a tela do vídeo ganhou descrição, autor, vídeo anterior, pausar, próximo
  vídeo, volume e progresso, percorridos com Tab ou com as setas para cima e para
  baixo. Cada botão diz o próprio atalho. Enter na descrição abre os comentários,
  e Enter no autor abre o perfil.
- Menu Ações: curtir, comentários, baixar, salvar, compartilhar e outras ações do
  vídeo ficam em um só menu. Em uma live do TikTok, ele começa pelas funções do chat.
- Guias: Feed inicial, Vídeos curtidos e Vídeos favoritos ficam no topo da tela.
  Curtidos funciona no TikTok e no YouTube Shorts; favoritos, só no TikTok.
- Ocultar interface: Alt+O deixa só o vídeo e os atalhos, sem controles para
  percorrer, e Alt+O mostra tudo de novo. A escolha vale também ao reabrir o
  aplicativo.
- Sons: o aplicativo toca sons curtos ao abrir, navegar pelos menus, confirmar,
  voltar, pesquisar e abrir uma lista.
- Atalhos que mudaram: Ctrl+Home vai para o primeiro controle da tela, em vez de
  voltar ao feed, e Ctrl+End vai para o último. Para voltar ao feed, pressione de
  novo o atalho da rede, como Ctrl+1 no TikTok. Ctrl+Enter deixou de existir:
  Ctrl+1 a Ctrl+4 já abrem a rede.
- Atalhos personalizados: se você já usava a tecla de um comando novo, a sua
  escolha é mantida. O comando novo recebe outra tecla, e o aplicativo avisa qual.
- Pesquisa: a lista abre com os primeiros resultados e o restante carrega sozinho,
  até 150. "Carregar mais resultados" traz mais 150. Nenhum vídeo toca enquanto a
  lista carrega.
- Curtidos e favoritos: as listas abrem mais rápido, em uma tela própria. Ao
  voltar para uma lista já carregada, você continua no vídeo em que parou.
- Comentários: dá para ordenar por mais recentes, mais antigos ou mais curtidos,
  quando a rede mostra esses dados. No TikTok, no Instagram e no YouTube, a
  leitura vai além da primeira página.
- Comentários: responder encontra o comentário exato que você escolheu, e o
  comentário publicado fica selecionado quando aparece na lista.
- TikTok: seguir e deixar de seguir o autor pelo menu Ações. O aplicativo só
  anuncia a mudança depois que o TikTok confirma e, se ele recusar, diz o motivo
  informado.
- TikTok: depois de entrar com a conta do Google, os vídeos podiam parar de passar.
  Agora o aplicativo confere se a conta entrou, avisa quando o login é confirmado,
  volta sozinho para os controles e deixa aberto o feed ou o vídeo de antes. Se não
  conseguir confirmar, diz o que o TikTok está pedindo.
- TikTok: se uma janela do site travar a troca de vídeos, o aplicativo diz qual é.
- TikTok: abrir vários vídeos seguidos de uma lista falha menos. Se o TikTok
  recusar um vídeo, o aplicativo avisa e tenta de novo depois de 20 segundos.
- TikTok: a publicação de um comentário é confirmada pela resposta do TikTok.
- Instagram: corrigidos casos em que o comentário era publicado, mas o aplicativo
  não confirmava. Se o Instagram abrir uma página indisponível, o aplicativo
  volta para os Reels.
- YouTube Shorts: o título e o canal são lidos do vídeo que está na tela.
- Abrir link: um endereço inválido é avisado sem fechar a janela nem apagar o que
  você digitou.
- Downloads: o motor de download agora se atualiza sozinho, sem perguntar, no
  máximo uma vez por dia, e também quando um download falha. Para desligar,
  desmarque "Atualizar o motor de download automaticamente" nas Configurações.

## 1.3.2 — 2026-12-10

- TikTok: o aplicativo abre o feed Para você. Sem login, a página inicial
  ia para Explorar, uma grade sem o feed, e próximo vídeo, curtir e a
  descrição falhavam.
- TikTok: a descrição deixa de repetir o texto do vídeo anterior.
- TikTok: curtir ou favoritar sem estar logado pede para entrar com F6,
  em vez de avisar que o TikTok não confirmou a alteração.
- TikTok: o botão Seguir ou Seguindo ao lado do autor volta a ser encontrado.
- TikTok: favoritar no feed confirma pela resposta do TikTok. O botão
  continua igual depois de salvo, e o aplicativo lia a ação como não confirmada.
- Kwai: pesquisa, perfil do autor e leitura de comentários. Curtir, seguir,
  salvar e publicar comentário não existem no site; o aplicativo avisa isso
  sem clicar. Os comentários, mesmo com login, só aparecem no aplicativo
  do celular.

## 1.3.1 — 2026-11-27

- TikTok: corrigida a captura de links durante a navegação para garantir que
  o aplicativo nunca pegue o link de outro vídeo presente no feed.
- TikTok: corrigida a navegação no feed para acompanhar com precisão o vídeo
  centralizado na tela.
- TikTok: a navegação por teclado agora pula automaticamente posts compostos
  apenas por fotos, evitando que a rolagem trave no meio do feed.
- TikTok: corrigida a interação com comentários para permitir cliques suficientes
  para responder e evitar cliques dispersos na página.
- TikTok: o leitor de telas agora avisa caso haja algum diálogo ou modal cobrindo
  o painel de comentários.
- TikTok: aprimorada a leitura de autor e descrição do vídeo através de atalhos de teclado.
- Instagram: corrigido o aviso de login para que só seja solicitado quando a conta
  estiver de fato desconectada.
- Instagram: corrigido o alerta para leitores de tela quando a visualização dos
  comentários exigir autenticação.
- Instagram: estabilizada a reprodução para não reiniciar o vídeo caso o elemento
  de mídia na página seja recriado.
- Janela no Windows: corrigida a restauração da posição da janela ao desminimizar
  o aplicativo.
- Login social: corrigida a vinculação de janelas de login social (como Google) para
  que permaneçam associadas à sessão principal.
- Volume inicial: padronizado para iniciar em 50% em todas as redes ao começar a
  reprodução, evitando picos de volume.
- Motor de downloads: atualizado o executável embutido do yt-dlp para a versão
  mais recente e compatível com as plataformas.
- Manutenção: compatibilidade de threads com o Python 3.14 e proteções no ambiente de build.

## 1.3.0 — 2026-10-07

- Meus vídeos curtidos e favoritos do TikTok: Alt+Shift+L lista os vídeos que
  você curtiu e Alt+Shift+F lista os favoritos, direto na aba de resultados.
  A lista abre assim que os primeiros 50 vídeos ficam prontos e continua
  carregando em segundo plano, até 500 vídeos. Dentro da lista, Enter abre o
  vídeo, Alt+seta passa para o próximo ou o anterior e Ctrl+R volta à lista.
  Alt+L descurte e Alt+F remove dos favoritos o vídeo aberto.
- Shorts curtidos no YouTube: com o YouTube Shorts aberto, Alt+Shift+L lista
  os Shorts que você curtiu.
- Download em lote: Ctrl+Shift+L baixa todos os vídeos da lista que está na
  tela, um por vez, pulando os que já estão na pasta. Pressione de novo para
  cancelar.
- Instagram: corrigido o vídeo que começava a tocar, parava e voltava do
  início ao abrir um Reel por link. Agora ele só começa depois de carregado
  e, se o Instagram recriar o player logo no começo, o vídeo continua de onde
  estava em vez de repetir o início.

## 1.2.2 — 2026-09-29

- Corrigida a navegação por Alt+seta (próximo/anterior vídeo), que no
  TikTok podia falhar repetidamente com "O TikTok não mudou de vídeo".
  Agora a troca de vídeo também tenta uma tecla de seta real, o que reage
  diretamente na própria plataforma e não depende de botões que podem
  mudar de marcação. Aplicado em TikTok, Instagram e YouTube.

## 1.2.1 — 2026-09-28

- Corrigido o empacotamento do instalador: o arquivo com o histórico de
  versões não estava incluído, e o diálogo de novidades falhava ao abrir
  logo após atualizar para a 1.2.0.

## 1.2.0 — 2026-09-28

- Rolagem automática dos vídeos: ativada, ela avança para o próximo vídeo
  sozinha quando o atual termina. Funciona com a janela do aplicativo em
  primeiro plano; em segundo plano, não funciona, por limitações do WebView2
  e das próprias plataformas — nesse caso, avance normalmente. Obrigado,
  @rafaela-sborges, pela contribuição e implementação.
- Controle de reprodução pelas teclas de mídia: pausar, retroceder e avançar
  os vídeos, tanto pelas teclas do teclado quanto pelas do fone de ouvido,
  quando disponíveis. Obrigado, @Davy, pela sugestão.
- Download de áudio: além do vídeo completo, agora também é possível baixar
  apenas o áudio. Obrigado, @Sasu, pela sugestão.
- Abertura de links direto pelo aplicativo: definindo o Accessible Reels
  como aplicativo padrão no Windows, links de TikTok, Instagram e YouTube
  Shorts abrem direto no app; qualquer outro tipo de link continua abrindo
  no seu navegador padrão.
- Corrigido o diálogo de atualizações: as novidades da versão aparecem uma
  única vez após atualizar, e essa mensagem não é exibida de novo depois.

Obrigado a todos pelas contribuições e sugestões!

## 1.1.1 — 2026-09-14

- Corrigido o empacotamento do motor de downloads para as versões atuais do
  PyInstaller. O instalador inclui o yt-dlp e o Accessible Reels o localiza
  corretamente após a instalação.

## 1.1.0 — 2026-09-14

Esta versão amplia o Accessible Reels para YouTube Shorts, melhora o controle
dos perfis e torna os atalhos mais flexíveis para uso com leitor de telas.

### Plataformas e navegação

- Adicionado suporte a YouTube Shorts, inclusive pesquisa, reprodução,
  navegação entre vídeos, perfil e download.
- A pesquisa e a navegação por perfis foram reforçadas em TikTok, Instagram e
  YouTube para preservar o foco nos controles acessíveis do aplicativo.
- O controle de seguir no TikTok agora consulta o estado real do perfil e
  informa se a conta foi seguida ou deixada de seguir.

### Atalhos e reprodução

- As Configurações ganharam a guia Atalhos: todos os comandos podem ser
  alterados em uma única lista e marcados como globais.
- Atalhos globais continuam funcionando com a janela minimizada, e Próximo ou
  Anterior aguardam a página terminar um comando em vez de serem perdidos.
- Minimizar o aplicativo não interrompe o vídeo da plataforma ativa.

### Downloads e estabilidade

- O download usa a sessão já aberta no navegador e inclui o yt-dlp no pacote
  para os casos em que ele for necessário.
- Foram melhoradas as mensagens de carregamento, login e recuperação de falhas
  temporárias das plataformas.

## 1.0.9 — 2026-09-13

- O instalador passou a validar os scripts incorporados do WebView2 antes de
  gerar uma release.
- A base de atualização e o runtime do navegador receberam verificações de
  integridade adicionais.

## 1.0.8 — 2026-09-13

- Ajustes de estabilidade no runtime WebView2 e no processo de atualização.
