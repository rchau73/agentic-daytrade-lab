# agentic-daytrade-lab

A rules-and-evidence crypto day-trading bot for Deribit: trades the range between the 0DTE options **put and call walls**, decides on 5-minute candles, enters on 30-second candles with an order-flow confirmation, exits in five steps, and is flat every day.
Every rule is tested against history, net of fees, before it trades; hard risk rules can never be broken.

Status: **product requirements** — [docs/product/PRD.md](docs/product/PRD.md). No code yet.

Planned stack: Python · NautilusTrader · FastAPI · PyTorch · LangGraph (the agents that build it) · vectorbt.

License: MIT
