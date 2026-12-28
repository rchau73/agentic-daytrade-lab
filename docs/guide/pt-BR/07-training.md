---
id: training
title: Treinamento
covers:
  - frontend/src/components/StatusStrip.tsx
  - frontend/src/components/TestMode.tsx
  - frontend/src/components/Manual.tsx
  - frontend/src/components/FlowCard.tsx
  - frontend/src/components/BookColumn.tsx
  - frontend/src/components/FlowLabels.tsx
checked: 2026-12-28
---

# 07 · Treinamento {#training}

Faça uma lição por sessão. Cada lição tem um objetivo, os passos, o que você deve ver e uma pergunta para se testar. A resposta de cada pergunta está entre parênteses.
Toda lição roda na testnet: as ordens são ordens reais na testnet, nunca na mainnet.

## Lição 1 · Ler a tela {#lesson-1}

- Objetivo: nomear cada chip e dizer se o bot pode operar agora.
- Passos: abra o Overview. Leia a faixa de status da esquerda para a direita. Abra cada popover. No popover Data, ache a idade de cada dado.
- Você deve ver: "Live", um valor de Auto · mode, um Day P&L com o progresso, um saldo, um regime de gama com o flip, "Flat" ou uma operação, e "✓ All fresh".
- Teste-se: o chip Data diz "× Walls 3 min" em vermelho. O bot pode entrar? (Não: as paredes têm mais de 2 min, C10.)

## Lição 2 · Auto, Teste e pausado {#lesson-2}

- Objetivo: mudar as chaves com segurança.
- Passos: abra o chip "Auto · mode". Aperte "Turn auto off" e leia o chip. Aperte "Turn auto on". Depois aperte "Switch to test (not counted)…", leia a caixa, confirme e ache a faixa. Volte com "Switch to counted…".
- Você deve ver: "Auto paused since …" em âmbar, depois "Auto on"; a faixa rosa "TEST · NOT COUNTED", depois sem faixa.
- Teste-se:
  - O bot está comprado 3/5 e você pausa. O que acontece? (Nenhuma fatia nova; os stops e as saídas ficam.)
  - Você muda para teste com uma operação contada aberta. Essa operação conta? (Sim: uma operação mantém o modo com que abriu.)
  - Uma operação de teste envia ordens reais? (Sim, na testnet.)

## Lição 3 · Uma operação manual na testnet {#lesson-3}

- Objetivo: abrir, gerir e fechar uma operação manual.
- Passos: confira que o bot está "Flat" e o chip Data está verde. Shift + clique 30 pontos abaixo do preço no gráfico de 30 s (uma compra limitada). Veja o aviso. Arraste a linha da entrada 10 pontos para baixo e solte. Cancele com "✕ Cancel". Depois aperte "Buy mkt", veja a execução e as linhas do bracket, e aperte Flatten.
- Você deve ver: avisos da ordem, da execução e do flatten; o selo MANUAL; o painel Manual position; o nome do chip "Bot trade · manual open".
- Teste-se: você dá Shift + clique acima do último preço. Que ordem é? (Um buy stop-limit: só executa se o preço subir até ele.)

## Lição 4 · Lendo o fluxo no T&T e no DOM {#lesson-4}

- Objetivo: seguir o método do capítulo 04 (DOM, depois T&T, depois decidir) e dizer "a favor, contra ou nada" em 10 segundos.
- Passos: ajuste a faixa do T&T · flow para a sessão. (1) No DOM, ache onde o livro está mais pesado e algum nível criado, retirado (⇣) ou absorvendo (⊠): diga a direção que ele sugere. (2) Nos T&T e no pulso, confira se a agressão empurra para esse lado e cresce; no card Flow, ache o lado que lidera e se o gate está cumprido. (3) Decida: entrar, esperar ou ficar de fora.
- Você deve ver: a razão e o gate mudando conforme o pulso muda de cor.
- Teste-se:
  - Os vendedores batem forte no bid, o preço não cai e o bid se recompõe. O que é? (Absorção: para uma compra naquele nível, bom.)
  - O DOM sugere alta: os bids estão mais pesados e um nível do ask foi retirado. Mas os T&T mostram linhas vermelhas maiores e o pulso fica vermelho. O que você faz? (Fica de fora: o T&T não confirma a sugestão do DOM. Sem confirmação, sem operação.)
  - O T&T · big players fica verde, o T&T · flow confirma e os asks do DOM são retirados rápido. O que é provável? (Um rompimento para cima: os dois T&T concordam e o DOM corre.)
  - O T&T · big players está verde, mas o T&T · flow está vermelho. O que você faz? (Espera: não está confirmado.)
  - Você está comprado. O T&T · big players fica vermelho rápido, o T&T · flow confirma o vermelho e os bids são retirados. O que você faz? (Sai, ou faz o que a saída do playbook diz: não espere o stop. É uma reversão contra a sua operação.)

## Lição 5 · O DOM a fundo {#lesson-5}

- Objetivo: usar a memória dos níveis e as médias.
- Passos: mude o "Group by". Clique numa marca de memória e leia a linha. Ache EMA 9, SMA 20 e VWAP na escada e compare com o gráfico de 5 minutos. Depois diga o que o DOM sugere (passo 1 do método) e espere o T&T confirmar ou não (passo 2).
- Você deve ver: a legenda das marcas e uma linha como "Revisited once since: held."
- Teste-se: o que quer dizer ⇣? (Liquidez retirada naquele preço.)

## Lição 6 · Marcações {#lesson-6}

- Objetivo: marcar 3 casos e 10 rótulos de fluxo numa sessão.
- Passos: marque um caso ★ num candle que você teria operado, com uma nota. Abra uma operação pela Performance, toque o replay e aperte L a cada mudança de fluxo.
- Você deve ver: ★ no gráfico e o caso na página Research; bandeiras ⚑ no replay e na lista de rótulos.
- Teste-se: você deve rotular um momento pelo que aconteceu 2 minutos depois? (Não: só pelo que dava para ver na hora.)

## Lição 7 · Revendo o que o bot fez {#lesson-7}

- Objetivo: explicar uma operação pelo diário.
- Passos: Performance, uma operação perdedora, replay. Leia o motivo de cada evento. Compare as saídas (X1–X6) com o gráfico. Leia a página Detail para aquele horário.
- Você deve ver: as entradas, as saídas e o stop, cada um com o motivo.
- Teste-se: "Exit 1 · X5-edge". Que nível é esse? (A borda próxima da próxima faixa de paredes.)
