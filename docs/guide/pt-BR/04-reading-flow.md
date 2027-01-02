---
id: reading-flow
title: Lendo o fluxo no T&T e no DOM
covers:
  - frontend/src/components/Tape.tsx
  - frontend/src/lib/cockpitTape.ts
  - frontend/src/lib/tapeFit.ts
  - frontend/src/components/FlowCard.tsx
  - frontend/src/lib/flowCard.ts
  - frontend/src/lib/flowState.ts
  - frontend/src/components/BookColumn.tsx
  - frontend/src/lib/profileSpan.ts
  - frontend/src/lib/ladderScroll.ts
  - frontend/src/lib/averages.ts
  - frontend/src/lib/levelMemory.ts
  - frontend/src/lib/domProfile.ts
  - frontend/src/lib/netLiquidity.ts
  - frontend/src/lib/domColumns.ts
checked: 2026-12-28
---

# 04 · Lendo o fluxo no T&T e no DOM {#reading-flow}

O bot só entra com o fluxo a favor. Você também deveria.

## Dois T&T (Times & Trades) {#tapes}

Cada linha é uma ordem agressora: as execuções de um milissegundo e de um lado formam uma linha.
▲ no verde quer dizer que um comprador pagou o ask. ▼ no vermelho, que um vendedor bateu no bid. Leia as cores primeiro.
Suas escolhas nos T&T ficam guardadas só neste aparelho.
No Cockpit cada T&T ocupa o seu painel: arraste o painel para baixo para ver mais linhas, para o lado para colunas mais largas. Cada coluna tem pelo menos a largura do seu texto na fonte que o seu navegador usa. Num T&T estreito o texto fica um pouco menor (até 10 px); mais estreito ainda, a hora perde os décimos, depois os segundos, antes que o preço ou o tamanho sejam cortados (o tooltip da linha tem a hora exata).

### T&T · big players {#big-players}

Ordens a partir do seu mínimo: 0,5, 1, 2, 5, 10 ou 20 BTC, escolhido no cabeçalho. Num dia muito calmo, 0,5 BTC mostra as maiores ordens que existem.
A cor do tamanho: laranja ≥ 10, roxo ≥ 20, azul ≥ 50, amarelo ≥ 100 BTC. Abaixo de 10 BTC, branco.
Os block trades aparecem só neste T&T, e não entram em nenhum número de agressão.

### T&T · flow {#flow-tape}

Sem o ruído: ordens na sua faixa, por padrão de 0,1 a menos de 1 BTC.
Os dois limites são seus. Uma sessão da Ásia calma pede 0,1–1; o horário dos EUA pode pedir 0,5–5.

### O pulso {#pulse}

Abaixo do T&T · flow: 60 células, uma por segundo. Cada uma fica verde ou vermelha pelo saldo de agressão daquele segundo na faixa.

## O card Flow {#flow-card}

O card mostra o estado do fluxo, a agressão, o gate do bot e o saldo dos grandes players.

### Agressão {#aggression}

"Buy 1.52× sell": qual lado lidera a agressão com decaimento, e por quanto.

### O gate {#gate}

"Gate 1.2× met · buy" é o gate de entrada do bot: a agressão com decaimento de um lado é pelo menos 1,2 × a do outro.
"Gate 1.2× not met" quer dizer sem entrada, e a entrada pendente é cancelada.
O card lê a razão do gate do bot. Ele não confere um saldo mínimo (o do bot é 0 hoje).

### Saldo dos big players {#big-net}

"Big players ≥ 1 BTC · 5 min: net +5.50 BTC": o saldo dos grandes players nos últimos 5 minutos.

### O estado do fluxo {#flow-state}

Long ou Short: For · Neutral · Turning · Against.
Roda em sombra (shadow): é registrado, mas nenhuma ordem o lê. Seus rótulos de fluxo são a referência contra a qual ele será julgado.

## O DOM {#dom}

As colunas: VP · Δ | Bid | Price | Ask | marca de memória | +/− 5m (Right 1, Right 2).
◀ marca o último preço. Níveis de 25 BTC ou mais ficam em negrito.
Atrás de cada número de Bid e Ask, uma barra de profundidade: verde a partir da direita nas compras (bids), vermelha a partir da esquerda nas vendas (asks), contra o maior tamanho na tela. As grandes ordens paradas aparecem num relance; o número fica por cima.
"Group by" define o tamanho da linha em USD.

### Rolar a escada {#dom-scroll}

Para ver outros níveis, role a escada: a roda do mouse ou o trackpad, um arrasto na escada (com o dedo no celular), ou ↑ ↓ e Page Up / Page Down depois de clicar na escada.
- Os tamanhos, a coluna VP, o delta, as bandeiras e as marcas acompanham as suas linhas. Um nível sem dados fica vazio.
- Right 1 e Right 2 mantêm as suas 10 linhas de cada lado do preço, mesmo com o preço fora da tela.
- Enquanto a escada está rolada, o chip "↕ scrolled · back in 3s" faz a contagem. Cada novo movimento recomeça a contagem.
- Com Auto-center ligado, a escada volta ao preço depois do tempo de "Back after" (3 s por padrão, de 1 a 10 s, guardado neste aparelho). Com Auto-center desligado ela fica onde está até você apertar ⟳ Center.
- ⟳ Center sempre traz de volta na hora.

### VP · Δ (Swing ou Day) {#dom-profile}

A coluna da esquerda responde: onde o volume negociou, e quem venceu cada preço?
Escolha o período em "VP · Δ Swing | Day", acima da escada. Cada DOM guarda a sua escolha neste aparelho.
- Swing: o perfil de volume ancorado (VPVR), desde o swing onde o movimento começou. É o mesmo que o gráfico de 5 min desenha.
- Day: de 00:00 UTC (21:00 BRT) até agora.
- Barra cinza: o volume naquele preço, contra o preço mais negociado do período.
- Sobre ela, uma barra fina: o delta de agressão (compra − venda) do mesmo período. Verde: os compradores dominaram. Vermelha: os vendedores. Ela é medida contra o preço mais desequilibrado do período, no período inteiro e não só nos preços na tela: esse preço ocupa toda a "Δ bar width", e cada outro preço fica em proporção. Assim, num rompimento para preços ainda não negociados, os preços novos mostram barras pequenas, a não ser que o delta deles chegue perto do maior do período.
- "Δ bar width" (ao lado do período): até onde a barra do delta pode ir, como parte da coluna, de 20 a 100 % (30 % por padrão). O preço mais desequilibrado do período ocupa essa largura; a barra cinza continua com a coluna inteira. Diminua para manter o perfil de volume legível embaixo do delta; aumente para ver melhor os deltas pequenos. Cada DOM guarda a sua escolha neste aparelho.
- Um delta diferente de zero tem sempre pelo menos 2 px de largura, então nunca some.
- Linhas só nesta coluna: POC vermelha (no meio da sua linha), VAH rosa (no topo da sua linha), VAL laranja (na base da sua linha). Os nomes POC, VAH e VAL também aparecem escritos.
- Um preço sem dados não tem barra. Passe o mouse numa célula para ver os números exatos (USD).

### +/− 5m {#dom-net}

BTC adicionado menos retirado em cada preço nos últimos 5 minutos, um número por preço: +12.4 verde (adicionado), −8.1 vermelho (retirado).
- Preços abaixo do preço atual vão na Right 1, preços acima dele na Right 2. Só as 10 linhas de cada lado são preenchidas.
- A linha do próprio preço atual vai no lado que o último negócio atingiu: Right 2 depois de uma compra, Right 1 depois de uma venda.
- Cada quantidade sai da soma quando faz 5 minutos. A página conta desde que abriu: depois de recarregar, as colunas ficam vazias e se enchem em 5 minutos.
- Só contam mudanças de 5 BTC ou mais. Tamanho negociado no preço é consumido, não retirado.
- A bandeira amarela ⚑ (5 BTC ou mais adicionados ou retirados no último segundo) também aparece aqui, antes do número da linha: ⚑ +26.0. Com a chave "Shadow" ligada, as bandeiras aparecem na faixa do Shadow.
- Como ler: um + grande num preço que a agressão continua atingindo é um iceberg ou uma recarga segurando o preço.

### Largura das colunas {#dom-widths}

Arraste a borda de uma coluna no cabeçalho para mudar a largura; a coluna ao lado cede ou toma a largura, e a escada mantém o tamanho.
Ou foque a borda e use ← ou → (4 px por toque). Clique duas vezes numa borda para voltar aquela coluna; "Reset widths" volta todas.
Nenhuma coluna fica mais estreita que os seus números. As larguras ficam guardadas neste aparelho, separadas para o DOM do Cockpit e o do celular.
O DOM do Cockpit tem 4 colunas da grade a partir de 1600 px e 5 a partir de 1280 px. Cada coluna de números é pelo menos tão larga quanto o seu maior número na fonte que o navegador usa (as fontes mudam de um sistema para outro). Quando não cabem todas, o perfil e a faixa do Shadow estreitam primeiro e depois o texto da escada fica um pouco menor (até 10 px), para que nenhum número seja cortado. Alargue o painel para ter texto de 12 px com a chave "Shadow" ligada.

### Médias na escada {#averages}

EMA 9 (verde), SMA 20 (amarela), SMA200 (roxa) e VWAP (branca) aparecem nas suas linhas, marcadas com o nome. Vêm do último candle de 5 minutos fechado. A SMA200 aparece quando o gráfico de 5 minutos tem 200 candles fechados.
Uma média fora da escada fica presa acima ou abaixo dela, com a distância.

### Memória dos níveis {#memory}

O que cada nível fez antes, guardado por 5 dias:
⊠ absorbed (absorvido) · ↺ delta turned (delta virou) · S defended (defendido; R para uma resistência) · ◇ iceberg? · ⇣ pulled (retirado).
Clique numa marca para ver a linha, por exemplo "Revisited once since: held."

## O método: DOM, depois T&T, depois decidir {#method}

O método do dono, numa linha: **o DOM indica a tendência e sugere o fluxo. O T&T valida a sugestão: a agressão precisa confirmar a leitura. Então é preciso tomar uma decisão.**

1. **DOM: a sugestão.** Leia onde o livro está mais pesado, onde a liquidez é criada ou retirada (⇣) e onde ela absorve (⊠). Isso sugere uma direção.
2. **T&T: a confirmação.** Confira se as ordens agressoras, compras ou vendas a mercado no T&T · big players e no T&T · flow, empurram nessa mesma direção e crescem: mais linhas, e maiores, daquela cor, o pulso se enchendo, a razão subindo. **Sem confirmação, sem operação.**
3. **Decidir.** Entrar, esperar ou ficar de fora, dentro das regras do playbook.

A absorção (absorption) vale para os dois lados: um lado bate forte e o preço não anda enquanto o lado passivo se recompõe. No seu nível, a seu favor, é bom. Contra a sua operação, é um alerta.

O que o bot faz hoje: o gate de entrada ao vivo lê a agressão do T&T (o "Gate 1.2×" do card Flow). O lado do DOM é lido pelo estado do fluxo, em sombra (shadow), e é gravado para os modelos. As regras estão no PRD, E4 §3 e o estudo M3 ([PRD](https://github.com/rchau73/agentic-daytrade-lab/blob/main/docs/product/PRD.md)); este guia só as explica.

### O papel de cada T&T {#tape-jobs}

Uma hipótese com que o dono opera (a autoridade é o PRD, E4 §3, e a decisão "o DOM sugere, o T&T confirma" de 28/12/2026, [PR #377](https://github.com/rchau73/agentic-daytrade-lab/pull/377)):

1. **T&T · big players**: as execuções maiores (as faixas de 1, 5 e 10 BTC para cima), a agressão institucional ou do "smart money". É o mais importante nos movimentos fortes. Ele deve virar rápido: vermelho numa tendência de venda, verde numa tendência de compra.
2. **T&T · flow**: as execuções menores. Ele confirma a tendência atual enquanto você está numa operação.
3. **Os dois concordam, e o DOM "corre feito louco"** (níveis retirados ou consumidos rápido): isso costuma marcar um rompimento, e a sua direção.
4. **A mesma combinação pode marcar uma reversão.** Quando ela é forte e contra a sua operação aberta, é um sinal para sair, não para esperar o stop. O "Flow against" do PRD (E4 §4) diz isso para o playbook. A saída do próprio bot na reversão ([decisão de 23/12/2026](https://github.com/rchau73/agentic-daytrade-lab/blob/main/docs/product/decisions/2026-12-23-exits-beyond-the-range.md)) roda em sombra (shadow) hoje: é registrada, mas não fecha uma operação ao vivo.

## Dado atrasado {#stale}

Se o chip Data está vermelho para o fluxo (mais de 1 s), não leia o T&T. O bot também não lê.
