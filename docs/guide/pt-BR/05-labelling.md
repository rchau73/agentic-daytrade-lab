---
id: labelling
title: Marcações
covers:
  - frontend/src/components/CaseForm.tsx
  - frontend/src/lib/cases.ts
  - frontend/src/components/FlowLabels.tsx
  - frontend/src/lib/flowLabels.ts
  - src/agentic_daytrade_lab/monitor/case_store.py
  - src/agentic_daytrade_lab/analyst/case_study.py
  - src/agentic_daytrade_lab/analyst/trades.py
  - src/agentic_daytrade_lab/research/flow_labels.py
checked: 2026-12-28
---

# 05 · Marcações {#labelling}

Dois jeitos de ensinar o bot: casos ★ ("I'd take this") e rótulos de fluxo ⚑.

## ★ Casos: "I'd take this" {#cases}

- Clique num candle de um gráfico do Overview, ou não clique em nenhum para usar o último candle fechado. Depois aperte "★ I'd take this".
- Escolha compra ou venda. Entrada, stop e alvo vêm preenchidos: o fechamento do candle, um tick além do extremo e a próxima parede. Mude se quiser.
- Escreva uma nota com o porquê, até 500 caracteres.
- Os casos ficam nesta máquina (`cases.json`). O bot nunca os lê. Edite ou apague na página Research.
- Toda noite o analista estuda cada caso: as características naquele momento, os 30 momentos passados mais parecidos e o seu plano repetido com taxas.
- Quando 10 casos ou mais têm o mesmo padrão, ele é proposto como hipótese em sombra, para você aprovar.

## ⚑ Rótulos de fluxo {#flow-labels}

- Abra o replay de uma operação do bot: Performance, depois clique numa operação.
- Num momento, aperte L, ou "⚑ Label this moment". O replay pausa. Escolha um rótulo:
  - Flow for the trade (fluxo a favor)
  - Flow turning against: should exit (virando contra: sair)
  - Absorption against (absorção contra)
  - Spike only: hold (só um pico: segurar)
  - Flow turning in favour: should add (virando a favor: aumentar)
  - Other (outro)
- Escreva uma nota, até 200 caracteres.
- Os rótulos são a referência contra a qual o estado do fluxo do bot será julgado. Hoje só as ferramentas de pesquisa os leem (`adl-research flow-labels`). O bot nunca os lê.

## Uma boa marcação {#good-label}

- Rotule o que dava para ver naquele segundo, não o que aconteceu depois.
- Rotule cada mudança, não cada segundo.
- Rotule também os momentos chatos e os perdedores: "Spike only" e "against" importam tanto quanto "for".
- Nunca rotule com dado atrasado.
- Use "Other" com uma nota curta quando nenhum servir.

## Quantas {#how-many}

Uma proposta, a confirmar: por semana, em cada sessão, reveja pelo menos 3 operações com cerca de 5 rótulos cada, e marque pelo menos 5 casos.
As sessões do analista hoje: Ásia 21:00–05:00 BRT, Europa 05:00–10:00 BRT, EUA 10:00–21:00 BRT.
As sessões se comportam de modo diferente, então os modelos precisam de cada uma.

O botão de cobertura da barra de carimbos ("⚑ 30 days", no cabeçalho da barra) conta os seus rótulos por sessão nos últimos 30 dias: Ásia 21–05, Europa 05–10, EUA 10–18 e fim dos EUA 18–21 BRT, com meta de cerca de 30 cada.

## Para onde vão {#where-they-go}

Os casos vão para o analista noturno (página Research). Os rótulos de fluxo vão para os estudos do estado do fluxo (E5).
Hoje nenhum modelo treina com eles automaticamente.

Um modo de prática está previsto para depois (ainda não existe): ele vai repetir um dia gravado e perguntar qual é o fluxo. As respostas serão salvas como "practice" (prática), separadas dos seus rótulos reais.

## Rótulos rápidos {#quick-labels}

Você pode rotular o fluxo no replay de uma operação do bot, ou ao vivo com a barra de carimbos (stamp bar) no Overview. No Overview, aperte L para armar a barra e depois 1–7 para carimbar o momento: sete tipos, incluindo "Shake-out / trap". U desfaz um carimbo em até 10 segundos, e N acrescenta um motivo. Em momentos calmos, no máximo uma vez a cada 15 minutos, pode aparecer uma pergunta aleatória "What is this?"; uma tecla a dispensa, e uma caixa de seleção na barra a desliga.
