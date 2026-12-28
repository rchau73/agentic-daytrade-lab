---
id: known
title: Lacunas conhecidas
covers:
  - src/agentic_daytrade_lab/bot/control.py
  - src/agentic_daytrade_lab/bot/manual.py
  - frontend/src/lib/flowLabels.ts
  - frontend/src/lib/cockpitTape.ts
checked: 2026-12-28
---

# 10 · Lacunas conhecidas {#known}

O que pode surpreender você hoje, até ser corrigido:

- A chave Auto do monitor e o `deploy.sh stop-bot` / `start-bot` compartilham uma chave: um `start-bot` religa o Auto. (Vem com a #373: a sua pausa vai sobreviver a ele.)
- Operações manuais feitas com o modo em "Test · not counted" são manuais, não de teste.
- Rótulos de fluxo precisam do replay de uma operação do bot. (Vem com a #371: rótulos rápidos no Overview.)
- Os ajustes dos T&T valem por aparelho: um celular e um computador podem mostrar T&T diferentes para o mesmo momento.
- O Flatten não pede confirmação.
- Uma mudança de modo chega ao bot em até um minuto, mas o chip mostra o modo novo na hora.
