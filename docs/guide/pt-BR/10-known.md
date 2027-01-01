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

- Operações manuais feitas com o modo em "Test · not counted" são manuais, não de teste.
- Os ajustes dos T&T valem por aparelho: um celular e um computador podem mostrar T&T diferentes para o mesmo momento.
- O Flatten não pede confirmação.
- Uma mudança de modo chega ao bot em até um minuto, mas o chip mostra o modo novo na hora.
