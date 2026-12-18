# Spec: interface — menu inicial, Player e comentários ordenáveis

- **Estado:** aprovada para implementação
- **Data:** 2026-12-14
- **Branch:** `feat/interface`
- **Origem:** entrevista de design com o mantenedor; cada decisão abaixo foi tomada nela.

## Problema

Hoje o aplicativo abre com o foco numa caixa de texto vazia e uma mensagem falada
que lista atalhos. Depois de abrir uma rede, a tela do Player só tem essa caixa:
pausar, avançar, curtir e todo o resto dependem de a pessoa já conhecer os
atalhos ou de procurar nos menus. Quem está começando não tem como descobrir o
que o aplicativo faz percorrendo a tela.

## Objetivo

Tornar as funções descobríveis por navegação, com o leitor de telas, sem tirar
nada de quem já usa os atalhos.

## Regra geral

**Nenhum sistema existente muda.** Todos os atalhos, menus, mensagens e fluxos
continuam como estão. Cada controle novo é só mais um caminho para uma ação que
já existe e passa pela mesma rota de código (`MainFrame.dispatch`). Onde esta
spec não diz o contrário, vale o comportamento de hoje.

## Entrega em três blocos

Cada bloco é implementado, testado e commitado antes do seguinte, nesta ordem.

---

## Bloco 1 — Menu inicial

### Comportamento

- É uma tela do painel esquerdo (`self.activities`), o mesmo que alterna entre
  Player, Comentários, Pesquisa e Chat da live.
- É a tela mostrada quando o aplicativo abre, e recebe o foco.
- É uma lista nativa (`wx.ListBox`) com o nome acessível "Menu inicial". Setas
  escolhem, Enter aciona.
- Itens, nesta ordem:
  1. TikTok
  2. Instagram
  3. YouTube Shorts
  4. Kwai
  5. Abrir link
  6. Configurações
  7. Ajuda de atalhos
  8. Sair
- Cada item de rede informa o estado local: "TikTok, não aberto" ou
  "TikTok, aberto". O aplicativo não afirma nada sobre login.
- Enter numa rede faz exatamente o que Ctrl+1 a Ctrl+4 fazem hoje: abre ou mostra
  a rede, e o painel esquerdo passa para o Player. O login continua sendo feito
  na página, com F6.
- Com o foco na lista, o atalho de "abrir a plataforma selecionada" (Ctrl+Enter)
  faz o mesmo que Enter no item destacado. Fora da lista, continua como hoje.
- Os outros itens acionam as ações existentes: `open_link`, `open_settings`,
  `show_help`, `exit`.
- Abaixo da lista há um texto curto e relível com a dica de F1 e F2. Ele não é
  falado sozinho.

### O que muda na tela

- Ao abrir, o aplicativo **não fala** mais a mensagem longa "Use Ctrl+1 para
  abrir TikTok...". Só o anúncio de foco da lista é ouvido.
- A linha fixa "Plataformas abertas nesta sessão" (`self.session_field`) sai da
  tela. A linha "Plataforma ativa" continua.
- Sem nenhuma rede aberta, Esc em outra tela (por exemplo, a Pesquisa) volta ao
  menu inicial, com o foco na lista e no item em que a pessoa estava, sem fala.
  Com uma rede aberta, o Esc faz o mesmo de hoje.

### Exceção conhecida

O aviso "Versão X disponível...", falado cerca de 2 segundos depois da abertura
no aplicativo instalado com atualização pendente, fica como está por decisão do
mantenedor. É a única fala de status aceita na abertura.

### Critérios de aceite

- [ ] Ao abrir o aplicativo, o foco está na lista "Menu inicial", no primeiro item.
- [ ] Nenhuma mensagem de status é falada na abertura, fora o aviso de
      atualização pendente.
- [ ] Ctrl+Enter sobre um item do menu abre esse item.
- [ ] Sem rede aberta, Esc na Pesquisa volta ao menu inicial e mantém o item.
- [ ] Os oito itens aparecem na ordem acima.
- [ ] Enter em cada rede produz o mesmo resultado que o atalho correspondente.
- [ ] O estado do item muda para "aberto" depois que a rede é aberta.
- [ ] Ctrl+1 a Ctrl+4 e o menu **Plataforma** funcionam como antes, com o menu
      inicial visível ou não.
- [ ] Depois de fechar um diálogo aberto na inicialização (novidades,
      atualização), o foco volta para a lista.

---

## Bloco 2 — Player

### Estrutura, de cima para baixo

| # | Controle | Tipo | Ação existente |
|---|---|---|---|
| 1 | Voltar | botão | nova: mostra o menu inicial |
| 2 | Pesquisar | botão | `search` |
| 3 | Ocultar interface | botão | `toggle_interface` |
| 4 | Descrição do vídeo | link | `open_comments` |
| 5 | Autor | link | `open_profile` |
| 6 | Vídeo anterior | botão | `previous_video` |
| 7 | Pausar / Reproduzir | botão | `toggle_playback` |
| 8 | Próximo vídeo | botão | `next_video` |
| 9 | Volume | controle deslizante | `volume_up` / `volume_down` |
| 10 | Progresso | controle deslizante | `seek_forward_15` / `seek_back_15` |
| 11 | Ações | botão | nova: abre o menu de ações |

Seções: **Vídeo** (4–5) e **Reprodução** (6–10). O botão Ações fica depois delas.

### Menu Ações

Pedido depois dos três blocos: os botões de ação soltos alongavam o caminho e
viraram um menu nativo.

| # | Item | Ação existente |
|---|---|---|
| 1 | Curtir | `toggle_like` |
| 2 | Comentários | `open_comments` |
| 3 | Baixar vídeo | `download_video` |
| 4 | Salvar | `toggle_favorite` |
| 5 | Compartilhar | `copy_link` |
| 6 | Seguir | `toggle_follow` (só TikTok) |

- Enter ou Espaço no botão abre o menu, já no primeiro item. Setas para cima e
  para baixo andam entre os itens, Enter aciona, Esc fecha sem fazer nada.
- Ao fechar, o foco volta para o botão Ações. A ação só roda depois que o menu
  fecha, porque ela pode levar o foco para outra tela.
- Cada item mostra o atalho configurado da ação. Seguir não tem atalho; Alt+G
  só lê se você segue o autor.
- Só as setas para cima e para baixo andam no menu; as laterais e o Tab não
  fazem nada.
- Numa live do TikTok, o menu começa pelas funções do chat (`toggle_live_chat` e
  `read_live_chat`). Num vídeo comum elas não aparecem, nem aqui nem no menu
  **Ações** da barra. A live é reconhecida pelo endereço da página, a mesma regra
  que o chat usa.
- Ao abrir uma live, o aplicativo diz uma vez: "Você está em uma live. As funções
  do chat estão no menu Ações."

### Navegação

- São controles nativos do wx, um por linha.
- Tab e Shift+Tab andam entre eles; seta para baixo e para cima também.
- Enter ou Espaço aciona botões e links.
- Nos controles deslizantes, seta para a direita e para a esquerda mudam o valor;
  seta para cima e para baixo continuam andando entre os controles.
- Quando uma rede abre a partir do menu inicial, o foco cai na **Descrição**
  (item 4). Acima dela ficam Ocultar interface, Pesquisar e Voltar.
- Ao voltar dos comentários ou da página (Esc, F6), o foco volta para o controle
  do Player em que a pessoa estava, não para o topo.
- Seta para a direita e para a esquerda não fazem nada fora dos controles
  deslizantes.

### Voltar

- Mostra o menu inicial e põe o foco na lista.
- Pausa o vídeo. A rede continua aberta, sem recarregar.
- Escolher de novo a mesma rede no menu inicial volta ao Player e retoma o
  vídeo, sem recarregar o feed (Ctrl+1 a Ctrl+4 continuam recarregando, como
  hoje). Um vídeo que a pessoa já tinha pausado antes do Voltar continua pausado.
- Não ganha atalho novo.

### Descrição e autor

- Uma linha cada; o texto quebra para outra linha quando é longo.
- Enquanto a página carrega, a descrição mostra "Carregando vídeo...". Isso
  vale para toda navegação que troca o vídeo (abrir a rede, um link, um
  resultado, voltar ao feed). Se a página responder com erro, o texto volta ao
  de "sem descrição", para não afirmar um carregamento que acabou.
- Os links são o controle nativo de link do Windows. O texto vai para ele sem o
  escape de "&" do wx, para o leitor de telas não ler "&&".
- Sem descrição ou autor, valem os textos de hoje ("Sem descrição disponível.",
  "Não identificado").
- Alt+A e Alt+D continuam falando o autor e a descrição.

### Nomes que mudam com o estado

- "Pausar" quando está tocando, "Reproduzir" quando está parado.
- "Curtir" / "Descurtir"; "Salvar" / "Remover dos salvos"; "Seguir" / "Deixar de seguir".
- O nome só muda depois que a página (ou, para Seguir, o perfil do autor)
  confirma o estado. Enquanto o estado é desconhecido, o nome é "Pausar ou
  reproduzir", "Curtir ou descurtir", "Salvar ou remover dos salvos" e "Seguir
  ou deixar de seguir".
- O estado confirmado vale para o vídeo em que foi confirmado: ao trocar de
  vídeo, os quatro nomes voltam ao estado desconhecido.
- Curtir, Salvar e Seguir são itens do menu Ações; o nome é definido quando ele abre.
- Seguir se chama "Seguir", "Deixar de seguir" ou, sem estado conhecido,
  "Seguir ou deixar de seguir". O estado vem do botão Seguir/Seguindo ao lado
  do autor, quando ele diz o estado em palavras, ou do perfil, depois de
  Alt+G ou de seguir pelo menu. O ícone sobre o avatar não diz o estado. O item
  só existe no TikTok, onde o perfil confirma a mudança antes do anúncio. Some
  quando o vídeo não tem botão de seguir (autor já seguido no Para você, ou o
  próprio vídeo). Se o TikTok recusar o clique, o aviso traz o motivo que ele deu.
- Em dezembro de 2026 o TikTok desfazia em segundos o seguir feito pelo navegador
  do computador (no aplicativo e no Chrome), mesmo respondendo que aceitou;
  deixar de seguir ficava. O aplicativo então diz que o TikTok não confirmou.
- Depois do clique em Seguir, o nome volta a "Seguir ou deixar de seguir" até o
  perfil confirmar. Se outro vídeo entrar enquanto o perfil é lido, o clique não
  acontece e o aplicativo pede para escolher Seguir de novo.
- Os nomes não esperam o primeiro clique: quando o vídeo chega, e quando
  Pausar ou Ações recebe o foco, o aplicativo pergunta à página se o vídeo está
  curtido, salvo e pausado e, no TikTok, se você segue o autor (uma leitura só,
  fora da fila de comandos, como a da posição). Curtido: TikTok, Instagram e
  YouTube. Salvo: TikTok e Instagram. Pausado: todas as redes. Se a página não
  mostrar o estado, o nome continua o de estado desconhecido. Ações não pergunta
  de novo só por causa do Seguir: com o ícone do avatar, a resposta seria a mesma.
- Se a rede mudar o estado sozinha, o nome pode ficar desatualizado até a próxima
  ação ou até F5.

### Volume e Progresso

- Volume: passos de 5 pontos percentuais, como hoje. Ao focar, o leitor de telas
  lê o valor atual.
- Progresso: passos de 15 segundos, o mesmo de Alt+Shift+Seta. Ao focar, lê a
  posição e a duração ("12 segundos de 45 segundos").
- O valor dos dois controles é exposto em palavras ("40%", "12 segundos de 45
  segundos"); o controle nativo exporia uma porcentagem do intervalo.
- Ao focar, o valor fica vazio até a página responder, para não ler como atual
  uma posição antiga.
- Home, End, Page Up e Page Down não fazem nada nesses controles. O mouse ainda
  não muda o valor.
- Depois de mexer, o aplicativo anuncia o novo valor, como já faz nos atalhos.
- O Progresso não fala sozinho enquanto o vídeo toca: a leitura só é atualizada
  quando o controle recebe o foco ou é acionado.
- Ler a posição ao focar é uma leitura fora da fila de comandos
  (`WebViewClient.read_position`, `window.__accessiblePosition` em
  `transport.js`), e não uma ação em `ACTIONS`: passar o foco por um controle não
  pode fazer um atalho apertado em seguida esperar ou ser recusado. Cada script
  de rede só informa qual é o vídeo na tela (`__accessibleActiveVideo`). É a
  única adição aos scripts neste bloco.

### Função que a rede não tem

O item não aparece no menu naquela rede (por exemplo, Curtir e Salvar no Kwai). O atalho
continua explicando o motivo, como hoje.

### Sem anúncio ao trocar de vídeo

Como hoje: Vídeo anterior e Próximo vídeo não falam nada. O foco fica no botão
acionado; descrição e autor são atualizados em silêncio.

### Guias

Pedido depois dos três blocos. No topo, antes de Voltar, fica um
controle de guias nativo: **Feed inicial**, **Vídeos curtidos** e **Vídeos
favoritos**. Seta para a direita e para a esquerda trocam de guia, e trocar
executa a ação que já existe: voltar ao feed, Alt+Shift+L ou Alt+Shift+F. As
três guias aparecem em todas as redes; a que a rede não tem é recusada antes de
ser mostrada como selecionada, com a mensagem "O Instagram não tem a lista de
vídeos curtidos." Curtidos existe no TikTok e no YouTube Shorts; favoritos, só
no TikTok. A guia selecionada acompanha o que está aberto, inclusive quando a
lista foi aberta pelo atalho. Ctrl+Home leva às guias; ao entrar no Player, o
foco continua indo para a descrição.

As três guias estão no mesmo nível, e o que vem abaixo é o conteúdo da guia
escolhida: os controles do Player no feed, e só a lista de vídeos em curtidos e
favoritos. A lista não fica dentro da Pesquisa: não tem campo, "Carregar mais
resultados" nem "Voltar ao feed" (a guia Feed inicial e Esc fazem isso). A
Pesquisa é outra tela, sem guias, e não mostra os vídeos de uma guia.

Trocar de guia com as setas deixa o foco nas guias. Seta para baixo, Tab ou Enter
entra na lista, e seta para cima no primeiro vídeo volta às guias. Pelo atalho, o
foco vai direto para a lista, a não ser que já esteja nas guias.

Uma guia só abre quando a pessoa para nela por meio segundo: a que é só atravessada
a caminho de outra não carrega nada. O que se fala ao abrir ("Carregando...",
"Voltando ao feed...") entra depois do nome da guia, sem cortá-lo, e voltar ao feed
pelas guias não tira o foco delas.

Enter numa guia nunca recarrega: entra no que ela mostra. Uma lista lida até o fim
nesta sessão volta como estava, no vídeo onde a pessoa parou, quando a guia é
escolhida de novo; uma curtida ou um favorito confirmado depois disso faz a lista
carregar de novo na próxima vez, e o atalho sempre carrega de novo.

Quando a lista chega, o foco só vai para ela se estava esperando por ela (na
lista vazia ou em lugar nenhum). Nas guias ele fica, e quem foi para a página
(F6) enquanto a lista carregava continua lá.

### Atalho no nome do botão

Pedido depois dos três blocos. Cada botão do Player diz, depois do nome, o
atalho que faz a mesma coisa: "Pausar Alt+P", "Próximo vídeo Alt+Seta para
baixo". É o atalho em uso, não o padrão, e muda junto com as Configurações.
Voltar e Ações não têm atalho. Volume e Progresso dizem os dois atalhos, o que diminui e
o que aumenta: "Volume Alt+Shift+Seta para baixo e Alt+Shift+Seta para cima".
Os links de descrição e autor ficam como estão.

### Pesquisar

Pedido depois dos três blocos. Um botão Pesquisar logo depois de Voltar abre a
pesquisa que já existe (o mesmo que Alt+E), com o foco no campo vazio, e diz
"Pesquise aqui: digite o que procura e pressione Enter." O atalho continua sem
essa fala, como sempre foi. O item de pesquisa saiu do menu **Ações** da barra.

Abrir a pesquisa (Alt+E ou o botão) limpa o campo, para uma pesquisa nova começar
do zero; a lista da anterior continua até chegarem os novos resultados. Quando uma
pesquisa não acha nada, o texto fica no campo para ser corrigido.

Enter no campo anuncia "Pesquisando ... A lista abre quando os resultados
chegarem." O aviso de página carregada não é dito nesse intervalo, para não
cobrir esse. O vídeo da tela para, e uma página oculta e silenciosa lê a pesquisa,
como nos curtidos, nas quatro redes. A lista abre com os primeiros 20 resultados
(ou com o que houver depois de 10 segundos), recebe o foco e o aplicativo diz
"20 primeiros resultados. O restante carrega sozinho...". O restante entra no fim
da lista em silêncio, sem mover o foco nem a seleção, até 150. No fim, uma fala
só: "Pesquisa concluída. N resultados." se a rede acabou antes, ou o total.

Como uma pesquisa não tem fim, "Carregar mais resultados" continua: traz mais 150
a partir do último, na mesma página oculta, e diz quantos são novos. Enquanto a
lista ainda carrega, ele responde "A lista ainda está carregando." Se a página
oculta não achar nada (login, verificação), a pesquisa é refeita na página
visível, onde F6 alcança o que a rede pede.

Só a tela da lista fala da lista. Sair dela (Esc, outra rede, menu inicial, outra
tela) antes de a lista abrir desiste da pesquisa ou dos curtidos, sem aviso.
Depois que a lista abriu, o restante continua carregando, mas o total, o fim e os
erros só vão para a barra de status enquanto a pessoa estiver em outra tela.

A tela se percorre como o Player: setas para cima e para baixo andam entre campo,
lista e botões, e Enter aciona o botão. A lista fica com as setas até a primeira
ou a última linha; depois da última, a seta para baixo chega a "Carregar mais
resultados". Num vídeo aberto por uma lista, Esc volta a ela, como Ctrl+R.

Curtidos e favoritos usam as mesmas teclas na lista, dentro da própria guia (ver
Guias). O nome da lista diz o que ela mostra ("Vídeos
curtidos", "Vídeos favoritos" ou "Resultados da pesquisa"). O restante dessas
listas carrega sozinho, sem o botão de carregar mais. Sair antes de a lista abrir
desiste dela. Elas são carregadas, não pesquisadas: o aviso é "Carregando seus
vídeos curtidos do TikTok...". Trocar de guia começa a carregar na hora, mesmo com
um comando em andamento, sem recarregar o feed. A lista abre com a primeira página
que a rede enviar (10 vídeos ou mais, ou o que houver depois de 6 segundos).

Uma página aberta só para listar vídeos (pesquisa, carregar mais, perfil, curtidos
e favoritos) não toca nada, desde o primeiro instante. O silêncio acaba quando a
pessoa abre um vídeo, pede para reproduzir ou entra na página com F6.

### Ocultar interface

Pedido depois dos três blocos. O botão, abaixo de Pesquisar, troca o painel por uma página vazia, sem
nenhum controle para percorrer; só os atalhos funcionam. A ação tem um atalho
próprio e configurável (padrão Alt+O), que oculta e mostra: é a única forma de
voltar, e Tab e Esc não saem da página vazia. Ao ocultar, o aplicativo anuncia
"Interface oculta. Alt+O mostra de novo."; ao voltar, "Interface visível.", com
o foco no controle de onde saiu. A página da rede continua na tela. Uma ação que
abre outra tela (comentários, pesquisa) mostra essa tela normalmente.

Oculta é uma escolha que fica até ser desfeita: um vídeo aberto depois, do feed,
da pesquisa, de uma lista ou do menu inicial (também ao reabrir o aplicativo),
também toca atrás da página vazia, e Esc ali volta à
lista de onde ele veio. A escolha fica salva e vale ao abrir o aplicativo de novo;
em Configurações, guia da janela, a caixa "Manter a interface oculta nos vídeos"
mostra e muda a mesma escolha.

### Início e fim da interface

Pedido depois dos três blocos, e a única exceção à Regra geral: Ctrl+Home deixou
de ser "Ir para o início" (voltar ao feed) e passou a levar o foco ao primeiro
controle da tela; Ctrl+End, novo, leva ao último, como num navegador. Voltar ao
feed continua no menu Plataforma e no atalho da própria rede pressionado de novo
(Ctrl+1 a Ctrl+4). Dentro de um campo de texto, as duas teclas vão ao início e
ao fim do texto. No menu inicial, que tem um controle só, vão ao primeiro e ao
último item. Com o foco na página da rede, não fazem nada.

### Compartilhar

Copia o link do vídeo e anuncia "Link copiado.", exatamente como Alt+C.

### Critérios de aceite

- [ ] As guias e os 11 controles aparecem na ordem da tabela, e todos são alcançáveis com
      Tab e com as setas para cima e para baixo.
- [ ] Cada controle produz o mesmo resultado e o mesmo anúncio que o atalho da
      ação correspondente.
- [ ] Enter em Ações abre o menu no primeiro item; Esc volta ao botão sem acionar nada.
- [ ] Ao abrir uma rede, o foco está na Descrição.
- [ ] Voltar mostra o menu inicial, pausa o vídeo e não recarrega a página.
- [ ] O nome de Pausar/Reproduzir, Curtir e Salvar só muda após a resposta da
      página.
- [ ] No Kwai, Curtir e Salvar não aparecem.
- [ ] O Progresso não gera fala enquanto o vídeo toca sem interação.
- [ ] O foco nunca fica preso num controle deslizante: seta para cima e para
      baixo sempre saem dele.
- [ ] Todos os atalhos existentes funcionam como antes.

---

## Bloco 3 — Comentários ordenáveis

### Comportamento

- Os scripts das quatro redes passam a devolver, para cada comentário, a data e o
  número de curtidas, quando a página os mostra.
- Na tela de comentários, antes da lista, há uma caixa de combinação **Ordenar**:
  1. Ordem da rede (padrão)
  2. Mais recentes
  3. Mais antigos
  4. Mais curtidos
- Trocar a opção reorganiza a lista, mantém o comentário selecionado quando ele
  continua na lista e anuncia, por exemplo, "Comentários ordenados por mais
  recentes." O foco fica na caixa.
- Se nenhum comentário carregado traz o dado da ordem escolhida, a lista não
  muda e o aplicativo diz isso ("Não foi possível ordenar por mais recentes:
  esta rede não mostrou a data dos comentários."), em vez de anunciar uma
  ordenação que não aconteceu.
- Com uma ordem escolhida antes, o anúncio de "N comentários carregados."
  ganha a frase da ordem em uso (ou a de que não foi possível ordenar).
- Uma resposta em andamento acompanha o comentário: o número dito no campo e
  na confirmação é o da posição atual.
- As respostas ficam logo abaixo do comentário que respondem; a ordenação
  compara os comentários principais.
- A caixa é a primeira parada do Tab na tela. A ordem escolhida vale até o
  aplicativo fechar; ao abrir de novo, volta a "Ordem da rede".
- O campo de detalhes do comentário mostra "Publicado: ..." e "Curtidas: ..."
  quando a rede informou o dado.
- Os scripts devolvem a data e as curtidas como a página mostra; a leitura em
  número, só para comparar, fica em `ui/comment_sorting.py`.
- Ao abrir os comentários, o foco continua indo para a lista, como hoje.
- Ler, responder e publicar comentários continuam como estão.

### Limites conhecidos

- As redes mostram datas aproximadas ("há 2 dias"); a ordem entre comentários do
  mesmo período pode não ser exata.
- A ordenação vale para os comentários já carregados, não para todos os do vídeo.
- Comentário sem data ou sem curtidas vai para o fim na ordenação correspondente.
- No Kwai, os nomes dos campos de data e curtidas não foram conferidos no site,
  que hoje não mostra os comentários na web.
- No TikTok, o seletor das curtidas do comentário não foi conferido numa página
  real; o da data já era usado nos testes do projeto.

### Critérios de aceite

- [ ] Cada rede tem um teste de DOM que confere data e curtidas lidas de HTML
      fictício.
- [ ] As quatro ordenações produzem a ordem esperada numa lista de exemplo.
- [ ] "Ordem da rede" devolve a ordem original.
- [ ] A troca de ordenação é anunciada uma única vez.
- [ ] Publicar e responder comentários seguem funcionando com qualquer ordenação.

---

## Sons da interface

Seis sons curtos, em `sons/<tipo>/`, tocados por `ui/sounds.py`:

| Pasta | Quando toca |
|---|---|
| `abrir` | O aplicativo terminou de abrir |
| `navegar` | A seleção muda no menu inicial, na barra de menus, no menu de ações e nos resultados da pesquisa |
| `confirmar` | Enter numa opção do menu inicial ou de um menu. Abrir um vídeo não toca |
| `voltar` | Esc fecha um menu, a pesquisa, os comentários ou o chat da live |
| `pesquisar` | A pesquisa abre, pelo atalho (Alt+E) ou pelo botão Pesquisar |
| `lista` | Uma lista abre com vídeos: resultados da pesquisa, curtidos ou favoritos. Os vídeos que chegam depois não tocam |

- Toca o primeiro arquivo `.wav` da pasta, em ordem alfabética: trocar o som é
  trocar o arquivo. Pasta vazia ou sem dispositivo de áudio não é erro.
- O som acompanha a fala, não a substitui: todo anúncio continua igual.
- Um atalho de teclado que dispara um item de menu não toca o som de confirmar.
- Ainda não há opção para desligar os sons.

## Fora do escopo

- Atalhos novos.
- Compartilhar direto para WhatsApp, Telegram ou e-mail.
- Anúncio automático do vídeo ao trocar, ou opção para isso nas Configurações.
- Lista de curtidos e favoritos no menu inicial.
- Indicar no menu inicial se a pessoa está logada.

## Acessibilidade

Normas em `.claude/skills/accessible-ui/standards.md`. Os critérios que esta
spec precisa respeitar:

- **WCAG 2.1.1 Keyboard** e **2.1.2 No Keyboard Trap**: tudo por teclado; os
  controles deslizantes não prendem o foco.
- **WCAG 2.4.3 Focus Order**: ordem de foco igual à ordem visual, de cima para
  baixo.
- **WCAG 3.2.1 On Focus**: focar um item não aciona nada.
- **WCAG 4.1.2 Name, Role, Value**: controles nativos, com nome que diz o
  propósito e estado exposto.
- **WCAG 4.1.3 Status Messages**: todo resultado passa por `MainFrame.status()`.
- **WCAG 1.4.2 Audio Control**: Voltar pausa o vídeo; pausa, mudo e volume
  funcionam em qualquer estado.

Cada bloco passa pelo `accessibility-reviewer` antes de ser mesclado, e termina
com um teste manual com o NVDA: ordem e texto da fala em cada controle.

## Como implementar

- Seguir `AGENTS.md` e as skills `accessible-ui` e `write-test`.
- O Player novo e o menu inicial entram como mixins em `ui/`, não como mais
  métodos em `ui/app_frame.py` (skill `extract-from-god-file`).
- Todo teste novo verifica a mensagem anunciada e o foco, não só que o controle
  existe.
