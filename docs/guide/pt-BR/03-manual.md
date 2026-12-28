---
id: manual
title: Operações manuais
covers:
  - frontend/src/components/Manual.tsx
  - frontend/src/components/ManualMenu.tsx
  - frontend/src/lib/manual.ts
  - frontend/src/lib/manualDesk.ts
  - frontend/src/chart/manualGestures.ts
  - src/agentic_daytrade_lab/bot/manual.py
  - frontend/src/components/TakeOver.tsx
  - frontend/src/lib/takeover.ts
  - src/agentic_daytrade_lab/bot/takeover.py
checked: 2026-12-28
---

# 03 · Operações manuais {#manual}

Você envia a ordem; o bot a executa, na mesma subconta da testnet. As regras são a C13 do PRD.

## Antes de começar {#before}

- O chip Bot trade diz "Flat". Ordens manuais são recusadas enquanto o bot tem uma operação aberta.
- O chip Data está verde.
- "Manual ▾" no gráfico de 30 s não está cinza. Se estiver, o motivo aparece ao lado.

## Enviar uma ordem {#place}

- Shift + clique no gráfico de 5 minutos ou de 30 segundos compra. Alt + clique vende.
- Ou abra "Manual ▾", aperte Buy ou Sell (isso arma o próximo clique) e clique num preço. Esc desarma.
- "Buy mkt" e "Sell mkt" executam na hora, a mercado.
- Uma compra acima do último preço é um buy stop-limit: só executa se o preço subir até ele (você compra "o movimento"). Abaixo do último preço é uma compra limitada (você compra "uma região"). No último preço, é uma limitada. A venda é o espelho.
- Um clique é uma fatia manual: 3 × a fatia do bot (3 × B ÷ 5, ou 3 × B ÷ 10 nos dias calmos). O painel Manual position mostra "1 slice = N USD · up to 5".

## O bracket {#bracket}

Toda entrada leva um stop 50 pontos contra, pendente na corretora (C7), e um alvo pelas regras de saída do bot (X1–X6).
O alvo é +50 pontos só quando não existe nível de saída. Quando um executa, o bot cancela o outro.

## Gerir {#manage}

- Arraste uma linha para mover uma entrada, um stop ou um alvo. Soltar o mouse confirma.
- A linha diz "pending" até o bot confirmar. Um movimento recusado volta, com o motivo.
- Um alvo que você moveu fica onde você pôs: ele deixa de seguir as regras de saída.
- "✕ Cancel" numa entrada pendente cancela a entrada com seu bracket.
- Cada ordem, execução e recusa aparece num aviso (toast) no canto inferior direito.

## Flatten (zerar) {#flatten}

O Flatten fecha toda a operação manual a mercado e cancela suas ordens.
**Não pede confirmação.** O que ele vai fazer aparece ao lado, por exemplo "Flatten: close 3 slices, cancel 4 orders".

## Assumir uma operação do bot {#take-over}

Com o Auto desligado e uma operação do bot aberta, o chip Bot trade mostra "Take over…" abaixo da operação. As regras estão no PRD E9.

- A confirmação diz o que muda: "The bot stops managing trade #N: no stop moves, exits, slices or re-entries. You manage it as a manual trade. It stays in the bot's book, marked taken over."
- Ela pergunta o porquê: escolha um motivo ("stop too far", "target too far", "flow turned against", "news", "other") e, se quiser, uma nota (até 200 caracteres). "Take over" fica cinza até um motivo ser escolhido.
- Depois o stop e os alvos da operação são suas linhas nos gráficos, marcadas "Taken over". Arraste o stop ou um alvo; "✕" cancela um alvo. O stop nunca é cancelado (C7): o Flatten fecha a operação.
- Os stops do bot para as fatias ficam num mesmo preço e se movem juntos.
- Depois de cada mudança aparece, ao lado de "Manual ▾", uma linha "why? (optional)". Escolha um motivo e clique Send, ou Skip. Ela nunca segura a mudança.
- "Turn auto on" não devolve a operação. O bot não abre entrada nova até ela fechar.
- A operação fica no livro do bot (o P&L conta para C3–C5, não para os limites manuais). O kill switch e C9–C11 continuam fechando-a.
- A página Performance e a revisão da operação mostram "taken over at HH:MM BRT".
- A partir do momento em que você assume, uma sombra (shadow) continua gerindo uma cópia da operação como o bot teria feito (as saídas, os stops no break-even, o runner; nunca uma ordem). O relatório noturno do analista coloca então o seu caminho ao lado do caminho do bot em cada operação assumida: o P&L líquido de taxas, o quanto o preço foi contra, o risco carregado e o tempo, agrupados por motivo e por setup.
- Take over fica cinza, com o motivo ao lado, enquanto o bot não puder entregar a operação: por exemplo, o kill switch a está fechando, ou o bot não está rodando.

## Limites {#limits}

- O bot não abre entrada nova enquanto houver uma operação ou uma entrada manual aberta.
- O livro manual tem limites próprios sobre B: −0,5 % por dia (ao atingir, a operação manual aberta é fechada) e −1,5 % por semana.
- Uma meta de +1 % por dia é mostrada, não imposta.
- No máximo 5 fatias.
- Uma divulgação de alto impacto (C9) e o kill switch também fecham ou cancelam as operações manuais.
- Operações manuais feitas com o modo em "Test · not counted" continuam sendo manuais, no livro manual.

## Diário {#journal}

Cada ação manual é registrada no diário (journal) do bot com o mercado como o bot o leu: OHLC, EMA 9, SMA 20, VWAP, RSI, as paredes, o gate de fluxo e a última decisão do bot.
Assim suas operações podem ser comparadas com as regras depois.
