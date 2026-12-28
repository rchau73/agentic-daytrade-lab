---
id: start
title: Comece aqui
covers:
  - frontend/src/App.tsx
  - frontend/src/components/MenuBar.tsx
checked: 2026-12-28
---

# 00 · Comece aqui {#start}

O monitor do ADL mostra o que o bot vê e faz, e deixa você conduzi-lo.
O bot opera BTC-PERPETUAL na **testnet** da Deribit: dinheiro de teste, mecânica real de ordens.
Ele nunca opera na mainnet.

O bot decide sozinho: uma decisão de 5 minutos, uma entrada de 30 segundos e uma confirmação de fluxo pelo T&T e pelo DOM.
Ele dimensiona cada operação a partir de B, o orçamento do dia, e para nos seus limites de perda.

## O que você pode mudar {#three-things}

1. **Auto**: se o bot pode abrir operações novas.
2. **Modo**: se as operações novas contam nos seus resultados ("Counted") ou não ("Test · not counted").
3. **Operações manuais**: suas próprias ordens, executadas pelo bot, enquanto o bot está zerado.

O capítulo 02 explica o Auto e o modo. O capítulo 03 explica as operações manuais.

## Ensine o bot {#teach}

Você também pode ensinar o bot, com casos ★ em candles e rótulos de fluxo ⚑ no replay de uma operação (capítulo 05).
Comece pelo Treinamento, Lição 1 (capítulo 07).

## Onde ficam as regras {#rules}

As regras de trading ficam no PRD ([docs/product/PRD.md](https://github.com/rchau73/agentic-daytrade-lab/blob/main/docs/product/PRD.md)).
Este guia as explica em palavras simples. Quando o guia e o PRD discordam, vale o PRD.
Quando a tela e este guia discordam, vale a tela: avise o PM.

## Como usar este guia {#how}

- "? Help", à direita da barra de menu, abre este guia. A tecla `?` também abre.
- O popover de cada chip de status termina com um link "? Help" para a seção certa.
- Um pequeno ? ao lado do título de um painel principal abre duas linhas de ajuda e um link para a seção certa.
- A troca de idioma no topo desta página fica guardada neste aparelho.
- As palavras da tela ficam em inglês nos dois idiomas. O guia as cita exatamente.
