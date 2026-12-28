---
id: glossary
title: Glossário
covers:
  - src/agentic_daytrade_lab/trading/constitution.py
  - src/agentic_daytrade_lab/data/indicators.py
checked: 2026-12-28
---

# 08 · Glossário {#glossary}

As palavras que a tela e este guia usam, em resumo.

## B {#b}

O orçamento do dia: o nocional da operação inteira, calculado às 00:00 UTC pela faixa do DVOL e pelo colateral, e fixado em BTC para o dia. Cada fatia e cada limite é uma parte de B.

## Fatia (slice) {#slice}

Um quinto de uma operação do bot (B ÷ 5), ou B ÷ 10 num dia calmo. Um clique manual vale 3 fatias.

## DVOL {#dvol}

O índice de volatilidade implícita de 30 dias do BTC na Deribit. Ele escolhe a faixa de B.

## Gama (gamma) {#gamma}

Como os dealers de opções fazem hedge. Gama positiva amortece os movimentos; negativa os persegue.

## Flip {#flip}

O preço onde o regime de gama troca de sinal.

## Parede (wall) {#wall}

Um strike com grande open interest de opções 0DTE. As paredes de put e de call delimitam as faixas do dia.

## VWAP {#vwap}

O preço médio da sessão ponderado pelo volume, desde 00:00 UTC.

## EMA 9 / SMA 20 {#averages}

As médias móveis de 9 e 20 períodos. O bot as lê em candles de 5 minutos.

## SMA200 {#sma200}

A média móvel simples de 200 períodos, roxa em todos os gráficos e no DOM (a de 5 minutos). Só desenhada: nenhuma regra a lê.

## Agressão (aggression) {#aggression}

Ordens a mercado: quem está com pressa.

## Agressão com decaimento (decayed aggression) {#decay}

A agressão somada, com as execuções mais antigas valendo menos.

## Absorção (absorption) {#absorption}

Agressão forte que não move o preço.

## Iceberg {#iceberg}

Uma ordem passiva que se recompõe depois de ser atingida.

## Sombra (shadow) {#shadow}

Calculado e registrado, mas nenhuma ordem usa.

## Counted e "Test · not counted" {#counted}

O modo de operação. Operações contadas (Counted) entram nos seus resultados e nos limites C3–C5. Operações de teste são ordens reais na testnet que não contam em nenhum livro, métrica nem limite C3–C5; elas têm limites próprios.

## C10 {#c10}

Sem entrada com dado atrasado.

## Testnet {#testnet}

A corretora de teste da Deribit: dinheiro de teste, mecânica real de ordens.

## bp {#bp}

Ponto-base: 0,01 %.
