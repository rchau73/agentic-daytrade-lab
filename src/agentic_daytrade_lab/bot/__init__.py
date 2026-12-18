"""The bot (#109): `adl-bot run` wires the playbook to the exchange, on a clock.

It only orchestrates. The rules are in `trading/` (the decision, the entries, the exits, the
constitution) and the orders in `execution/`; this package reads the recorders' stores as they
are written, calls those rules at the right closes, sends what they decide through the order
client, and journals everything under `<root>/journal/<ASSET>/<day>.jsonl`, which the monitor
reads (`monitor/trades.py`).
"""
