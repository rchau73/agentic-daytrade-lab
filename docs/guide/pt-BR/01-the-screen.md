---
id: the-screen
title: A tela
covers:
  - frontend/src/components/StatusStrip.tsx
  - frontend/src/lib/strip.ts
  - frontend/src/lib/status.ts
  - frontend/src/lib/openTrade.ts
  - frontend/src/components/MacroPanel.tsx
  - frontend/src/lib/layers.ts
  - frontend/src/chart/volumeProfilePrimitive.ts
  - frontend/src/components/CandleCountdown.tsx
  - frontend/src/lib/countdown.ts
  - frontend/src/chart/PriceChart.tsx
  - frontend/src/chart/setup.ts
checked: 2026-12-28
---

# 01 · A tela {#the-screen}

O Overview é a página ao vivo. No topo fica a faixa de status; abaixo, os gráficos, o card Flow, o DOM e os dois T&T.

## A faixa de status {#status-strip}

Uma linha de chips no topo do Overview. Clique num chip para ver tudo num popover; a última linha leva a este guia. Esc ou um clique fora fecha.

### BTC-PERPETUAL · Live {#stream}

O stream da Deribit pelo nosso servidor. "Stream lost" com um ponto âmbar quer dizer que a página está reconectando.

"! Bot offline since 16:47 BRT" logo abaixo, em âmbar, quer dizer que a conexão do próprio bot com a Deribit está fora há mais de 30 segundos: queda de internet, ou o bot não está rodando (um restart, uma queda de energia). Os stops continuam na corretora enquanto isso. Quando o bot volta, ele lê a posição, as ordens e as execuções na corretora e registra no journal o que encontrou ("reconciled while down"). A mesma linha aparece no popover Data.

### Auto · mode {#auto-mode}

Por exemplo "Auto on · Counted". Âmbar quer dizer pausado. Vermelho, kill switch acionado. Borda rosa tracejada quer dizer que o modo é "Test · not counted".
O capítulo 02 explica: [O chip Auto](/help/auto-test-paused#auto-chip).

### Day P&L {#day-pnl}

O resultado contado de hoje em BTC (dia UTC). Ao lado, o progresso até a meta do dia (+1 % de B) ou até o limite de perda diária (−0,5 % de B).
"⚠" aparece a partir de 75 % do limite. Perdas aparecem do mesmo tamanho que ganhos.
O popover mostra também a semana. Operações de teste e manuais não entram nesses números.

### Balance {#balance}

O saldo de margem na testnet, em USD. O popover mostra B e a sua faixa de DVOL.
"½ size" aparece nos dias calmos: fins de semana, feriados da NYSE e de 24/12 a 1/1. Nesses dias a fatia (slice) tem metade do tamanho.

### Gamma · 0DTE {#gamma}

O regime de gama dos dealers a partir das paredes (walls) de opções do dia, com o preço do flip.
▲ Positive: as faixas tendem a segurar. ▼ Negative: os movimentos correm e as faixas rompem mais fácil. ◆ Neutral: pouca gama de dealer perto do preço.

### Bot trade {#bot-trade}

"Flat" (zerado), ou por exemplo "Long 3/5 · avg 94,180.0 · +7.1 bp": 3 de no máximo 5 fatias abertas, o preço médio e o movimento em pontos-base.
O nome do chip vira "Bot trade · manual open" enquanto você tem uma operação manual, e "Bot trade · taken over" enquanto você gere uma operação do bot que assumiu (com o Auto desligado o popover mostra "Take over…": veja 03 · Operações manuais).

### Data · C10 {#data}

"✓ All fresh · oldest 0.4 s", ou o dado atrasado em vermelho, por exemplo "× Walls 3 min".
Os limites: candles de 30 s, 45 s; paredes, 2 min; fluxo, 1,5 s. Com um dado atrasado o bot não entra (C10).
A idade do fluxo é o tempo desde a última vez que o gravador confirmou estar em dia com a Deribit, várias vezes por segundo: um mercado parado continua em dia; uma conexão perdida, uma falha na sequência do book ou um gravador atrasado ficam atrasados em até 1,5 s.

### Layers ▾ {#layers}

O que os gráficos desenham: paredes, médias, marcas da sombra (shadow), seus casos e mais. Três presets: "Trading", "Walls only" e "Review". A escolha fica guardada neste aparelho.

### Perfil de volume {#volume-profile}

Os gráficos de 5 min e 30 s desenham o perfil de volume na borda direita ("Volume profile" em Layers ▾). "VP: Swing | Day | Both", no cabeçalho de cada gráfico, escolhe qual; cada gráfico guarda a sua escolha neste aparelho.
- Swing: o perfil ancorado (VPVR), desde o swing onde o movimento começou, em azul, com a faixa do nó.
- Day: desde 00:00 UTC (21:00 BRT), em cinza.
- Both: os dois lado a lado, o Swing na borda e o Day logo à esquerda.
- Cada perfil tem as suas linhas no gráfico: POC vermelha, VAH rosa, VAL laranja, cada uma com uma etiqueta ("POC 48,500.0"). As linhas do Day são tracejadas e marcadas "Day POC".
- Num replay (playback) de trade, os dois perfis aparecem como estavam no momento do replay.
- Só desenhados: nenhuma regra os lê.

### Contagem do candle {#candle-countdown}

Todo gráfico de preço (5 min, 30 s, 15 min, 1 h e a revisão de um trade) mostra um selo no canto inferior direito, acima do eixo do tempo: "⏱ 5m 02:41", o tempo que falta para o candle em formação fechar e o próximo começar.
- Formato: "02:41" nos gráficos de 5 min e 15 min, "0:27" no de 30 s, "0:57:41" no de 1 h.
- Branco; âmbar em negrito nos últimos 5 s. Pisca uma vez quando o novo candle começa (não com "reduzir movimento" ligado).
- Conta pelo relógio do servidor, não o deste aparelho, até a fronteira UTC do candle. Na revisão de um trade conta o tempo do replay (playback), na velocidade do replay.
- "— —", apagado, quando o stream está atrasado (stale) ou o relógio do servidor ainda não chegou; passe o mouse para ver o motivo.
- O gráfico deixa espaço à direita do último candle para ele, então ele nunca cobre um candle nem o eixo de preço.

## Os gráficos {#charts}

Quatro gráficos: 5 min, 30 s, 15 min e 1 h. Cada um desenha os seus candles com EMA 9 (verde), SMA 20 (amarela), VWAP (branca) e SMA200 (roxa), todas dos seus próprios candles.
- SMA200: a média dos últimos 200 candles fechados daquele gráfico. Começa no 200º candle. Com menos histórico ela não aparece, e o cabeçalho diz quantas barras ainda faltam, por exemplo "SMA200 · needs 50 more bars". Um candle que falta é pulado, nunca preenchido. No 1 h ela precisa de uns 8,3 dias de histórico; o monitor guarda 9 dias de candles.
- Roxo é só a SMA200. A VAH é rosa. As linhas de σ do dia (±1σ, ±2σ) e os pontos de swing são verde-menta.
- Embaixo de cada gráfico: volume (BTC) e RSI 14 com guias em 70, 50 e 30. Os gráficos de 5 min e 30 s também mostram o delta (BTC). Arraste a linha entre dois painéis para mudar as alturas.
- Num replay (playback) de trade, as médias aparecem como estavam no momento do replay.
- A SMA200 é só desenhada: nenhuma regra a lê.

## Nomes das saídas {#exits}

- X1 EMA 9 · X2 SMA 20 · X3 VWAP.
- X4: o topo anterior (swing high; o fundo, swing low, para uma venda).
- X5: a próxima faixa de paredes. X5-edge é a borda próxima, X5-wall o meio, X5 a borda distante.
- X6: os mesmos três níveis da faixa seguinte.

A saída fica pendente na corretora e executa ao toque. Os níveis são relidos a cada fechamento de 5 minutos.
No card da operação, "Exit 1 · X5-edge 48,144.0 · 20 % resting" quer dizer a saída número 1, pendente no nível X5-edge. O número não é o nível.

## Painéis macro {#macro}

Abaixo do gráfico de 5 minutos: DVOL, VIX, DXY, os juros dos EUA e o volume dos ETFs.
Cada um mostra o último valor, a variação em 30 minutos, a correlação ρ com o BTC em 24 h e a fonte. É contexto, não sinal.
