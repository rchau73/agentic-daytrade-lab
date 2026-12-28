---
id: reading-flow
title: Lendo o fluxo no T&T e no DOM
covers:
  - frontend/src/components/Tape.tsx
  - frontend/src/lib/cockpitTape.ts
  - frontend/src/components/FlowCard.tsx
  - frontend/src/lib/flowCard.ts
  - frontend/src/lib/flowState.ts
  - frontend/src/components/BookColumn.tsx
  - frontend/src/lib/averages.ts
  - frontend/src/lib/levelMemory.ts
checked: 2026-12-28
---

# 04 · Lendo o fluxo no T&T e no DOM {#reading-flow}

O bot só entra com o fluxo a favor. Você também deveria.

## Dois T&T (Times & Trades) {#tapes}

Cada linha é uma ordem agressora: as execuções de um milissegundo e de um lado formam uma linha.
▲ no verde quer dizer que um comprador pagou o ask. ▼ no vermelho, que um vendedor bateu no bid. Leia as cores primeiro.
Suas escolhas nos T&T ficam guardadas só neste aparelho.

### T&T · big players {#big-players}

Ordens a partir do seu mínimo: 1, 2, 5, 10 ou 20 BTC, escolhido no cabeçalho.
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

As colunas: Bid | Price | Ask | marca de memória. ◀ marca o último preço. Níveis de 25 BTC ou mais ficam em negrito.
"Group by" define o tamanho da linha em USD.

### Médias na escada {#averages}

EMA 9 (verde), SMA 20 (amarela) e VWAP (branca) aparecem nas suas linhas. Vêm do último candle de 5 minutos fechado.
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
