---
id: auto-test-paused
title: Auto, Teste e pausado
covers:
  - frontend/src/components/TestMode.tsx
  - frontend/src/lib/tradingMode.ts
  - frontend/src/lib/manual.ts
  - frontend/src/components/Manual.tsx
  - src/agentic_daytrade_lab/bot/manual.py
  - src/agentic_daytrade_lab/bot/control.py
  - src/agentic_daytrade_lab/bot/trading_mode.py
  - scripts/deploy.sh
checked: 2026-12-28
---

# 02 · Auto, Teste e pausado {#auto-test-paused}

Três chaves respondem a três perguntas: o bot pode abrir operações novas (Auto), as operações novas contam (o modo), e é preciso parar tudo (o kill switch).

## O chip Auto {#auto-chip}

O chip "Auto · mode" da faixa de status mostra as duas chaves, por exemplo "Auto on · Counted" ou "Auto paused since 14:05 BRT · Test · not counted".
Âmbar quer dizer pausado. Vermelho, kill switch acionado. Borda rosa tracejada quer dizer "Test · not counted".
Clique no chip: o popover tem a chave do Auto e a chave do modo de operação.

## Auto: o bot pode abrir operações novas? {#auto}

Clique no chip "Auto · mode" e depois em "Turn auto off". Age na hora, sem confirmação.

- Pausado quer dizer nenhuma entrada nova do bot. As entradas pendentes do bot são canceladas.
- Uma operação do bot já aberta para de ser montada (nenhuma fatia nova). Ela termina com seus stops e saídas. Os stops continuam na corretora.
- O chip mostra "Auto paused since 14:05 BRT", ou "Auto paused, finishing trade 5990001…" enquanto essa operação corre.
- Com o Auto pausado você pode assumir a operação aberta do bot: veja "Assumir uma operação do bot" em 03 · Operações manuais. Uma operação assumida continua sua quando o Auto volta: o chip mostra "Auto paused · trade 5990001 taken over".
- Suas ordens manuais continuam funcionando com o Auto pausado.
- "Turn auto on" libera de novo as entradas do bot.
- O botão fica cinza quando o bot não está rodando ("its state is older than 5 s"). O Auto não liga o bot.

## Modo: uma operação nova conta? {#test}

Clique em "Switch to test (not counted)…", leia a caixa e confirme (ou Cancel).

- Daí em diante, as operações novas do bot são de teste. São **ordens reais na testnet**, não paper trading. Não contam em nenhum livro, painel, taxa de acerto, resultado do analista nem nos limites C3–C5.
- Operações de teste param nos próprios limites: −0,5 % de B por dia e −1,5 % de B por semana.
- O bot lê a chave em até um minuto. Uma operação mantém o modo com que abriu.
- Uma faixa rosa "TEST · NOT COUNTED" aparece em todas as páginas. A página Performance tem um painel Test com os números de teste.
- "Switch to counted…" volta.
- Operações manuais nunca são de teste. Elas vão para o próprio livro manual, seja qual for o modo.

## Kill switch: parar tudo {#kill}

`deploy.sh stop-bot --flatten` cancela todas as ordens, zera a posição a mercado e fica parado (C11).
O chip fica vermelho: "Auto off · kill switch". O monitor não aciona nem libera. Só `deploy.sh start-bot` libera.

## O que sobrevive a um reinício {#restart}

- Auto pausado: sim. Fica no arquivo de controle do bot.
- O modo: sim. Fica em `settings/trading_mode.json`. Um arquivo ausente ou quebrado vale como Counted, nunca como teste.
- O kill switch: sim, até o `start-bot`.
- Uma operação manual aberta: o bot a retoma pelo diário (journal).
- Uma operação do bot aberta: sim, depois de um deploy, um crash, uma queda de energia ou de internet (#393). O bot lê a posição, as ordens e as execuções na Deribit (a corretora é a verdade) e o contexto no journal. Ele registra o que encontrou e quanto tempo ficou fora. Um deploy não espera mais a operação fechar. Só espera uma ordem a caminho da Deribit e o preço numa wall.
- Auto pausado e nenhuma operação aberta: os deploys e os trabalhos pesados da noite (o benchmark de código, os estudos) não esperam mais o preço sair de uma wall. Nenhuma operação pode ser aberta ali. Eles ainda esperam uma ordem a caminho da Deribit ou dados atrasados. Com o Auto ligado (operação manual incluída, já que você pode operar à mão) ou uma operação aberta, as walls voltam a contar.
- Uma posição ou ordens que o journal não conhece: a conta é só do bot, então a posição vira uma operação do bot "found on the exchange". O stop dela é mantido, ou colocado na hora. As ordens que servem para ela ficam, o resto é cancelado.

## Atenção {#watch-out}

- A chave Auto do monitor e o `deploy.sh stop-bot` / `start-bot` são a mesma chave. Então o `deploy.sh start-bot`, que o PM roda depois de um deploy, religa o Auto, mesmo que você o tenha pausado.
- "Turn auto on" também desfaz uma pausa feita com `stop-bot`.
- "Test · not counted" não é paper trading: as ordens são ordens reais na testnet.

> Vem com a #373 (ainda não está no ar): uma pausa feita por você no monitor vai sobreviver ao `deploy.sh start-bot` do PM. Só "Turn auto on" ou o seu próprio `start-bot --owner` vão desfazê-la.
