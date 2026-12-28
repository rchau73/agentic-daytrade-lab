---
id: reviewing
title: Revendo o que o bot fez
covers:
  - frontend/src/components/PerformancePage.tsx
  - frontend/src/components/ReviewPlayback.tsx
  - frontend/src/lib/reviewPlayer.ts
  - frontend/src/components/DetailPage.tsx
  - frontend/src/lib/tradingMode.ts
checked: 2026-12-28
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

## Painel Test {#test-panel}

Na página Performance: os números das operações de teste ("Test · not counted") e os limites próprios delas. Eles não entram em nenhum outro número dessa página.
