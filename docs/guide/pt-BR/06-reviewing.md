---
id: reviewing
title: Revendo o que o bot fez
covers:
  - frontend/src/components/PerformancePage.tsx
  - frontend/src/components/ReviewPlayback.tsx
  - frontend/src/lib/reviewPlayer.ts
  - frontend/src/components/DetailPage.tsx
  - frontend/src/lib/tradingMode.ts
  - frontend/src/lib/shadow.ts
checked: 2026-12-30
---

# 06 · Revendo o que o bot fez {#reviewing}

Onde ver o que o bot fez, e por quê: a página Performance, o replay de uma operação e o diário em Detail.

## Performance {#performance}

Os livros, o gráfico de P&L e a lista de operações. Clique numa operação, na lista ou no gráfico, para ver o replay.
Uma operação do bot que você assumiu mostra "taken over at HH:MM BRT" na lista e na faixa do replay. Ela fica no livro do bot.

## Replay {#playback}

O Overview repete a operação com o T&T e o livro gravados.
Espaço toca ou pausa. ← / → anda um candle de 30 s. Shift + ← / → pula para o evento anterior ou seguinte do bot. L rotula o momento.

## Log de eventos {#event-log}

Abaixo do replay: cada sinal, entrada, saída, stop e mudança do estado do fluxo, com o motivo.

## Detail {#journal}

A página Detail é o diário (journal) do bot de um dia UTC: cada decisão e cada ordem, com o motivo.

## Sombras de direção {#direction-shadows}

Duas sombras que testam, sem nenhuma ordem, o que o bot faria com duas outras regras de direção. As duas estão na página Detail, em "Shadow trades", na tabela "Direction shadows · σ defence and phase A, beside the live decision". Nos gráficos de 5 min e de 30 s, as entradas delas aparecem como "Shadow σD" e "Shadow PA".

- **σ defence** (defesa do σ): quando a faixa da wall está a até uma largura de faixa de um nível ±1σ ou ±2σ do dia, ela assume a defesa da wall: compra numa faixa de put e vende numa faixa de call. Faz isso em gamma positivo e negativo, também quando o bot ao vivo seguiria a tendência ou ficaria de fora.
- **phase A** (fase A): ela segue a decisão ao vivo só quando a faixa está na fase A de Wyckoff (a primeira parada depois de um movimento); fora disso, fica de fora.

Cada linha é um fechamento de 5 minutos numa faixa de wall: a decisão ao vivo, o que cada sombra decidiu (com o motivo ao passar o mouse), o nível σ mais próximo em larguras de faixa e em bp, a fase de Wyckoff e o regime de gamma. "No sigma for the day" quer dizer que o σ do dia não foi lido: ele falta, não é zero.

Uma operação sombra usa as entradas, stops, alvos e saídas de hoje, simulados nos candles de 30 s. O resultado já desconta as taxas. Nunca é uma ordem, e nunca entra no P&L nem em Performance. A dica (tooltip) mostra a divisão que o dono revisa: a faixa de σ (under 0.5 width, 0.5–1 width) e o regime de gamma.

## Painel Test {#test-panel}

Na página Performance: os números das operações de teste ("Test · not counted") e os limites próprios delas. Eles não entram em nenhum outro número dessa página.
