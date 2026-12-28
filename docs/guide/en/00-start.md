---
id: start
title: Start here
covers:
  - frontend/src/App.tsx
  - frontend/src/components/MenuBar.tsx
checked: 2026-12-28
---

# 00 · Start here {#start}

The ADL monitor shows what the bot sees and does, and lets you steer it.
The bot trades BTC-PERPETUAL on Deribit **testnet**: test money, real order mechanics.
It never trades mainnet.

The bot decides on its own: a 5-minute decision, a 30-second entry, and a flow confirmation from the T&T and the DOM.
It sizes every trade from B, the day budget, and stops at its loss limits.

## What you can change {#three-things}

1. **Auto**: whether the bot may open new trades.
2. **Mode**: whether new trades count in your results ("Counted") or not ("Test · not counted").
3. **Manual trades**: your own orders, executed by the bot, while the bot is flat.

Chapter 02 explains Auto and the mode. Chapter 03 explains manual trades.

## Teach it {#teach}

You can also teach the bot, with ★ cases on candles and ⚑ flow labels in a trade's playback (chapter 05).
Start with Training, Lesson 1 (chapter 07).

## Where the rules live {#rules}

The trading rules live in the PRD ([docs/product/PRD.md](https://github.com/rchau73/agentic-daytrade-lab/blob/main/docs/product/PRD.md)).
This guide explains them in plain words. When the guide and the PRD disagree, the PRD wins.
When the screen and this guide disagree, the screen is right: tell the PM.

## How to use this guide {#how}

- "? Help" at the right of the menu bar opens this guide. The `?` key opens it too.
- Each status chip's popover ends with a "? Help" link to the right section.
- A small ? beside a main panel's title opens two lines of help and a link to the right section.
- The language switch at the top of this page is remembered on this device.
- The screen's words stay in English in both languages. The guide quotes them exactly.
