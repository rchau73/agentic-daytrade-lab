"""A slice's size: B ÷ 5 of margin, in USD contracts of the inverse perpetual (#109).

C2 gives each slice B ÷ 5 of **margin**. How many USD of BTC-PERPETUAL that margin carries is
the leverage, a setting (`ADL_BOT_LEVERAGE`, 5 by default) the owner chooses:

    contracts = floor(B / 5 * leverage / 10) * 10 USD
    margin    = contracts / leverage        (what `check_order` checks against B / 5)

At 5, a full trade of 5 slices is 5 B of exposure: one margin balance at the 20 % band, 2.5
at the 50 % band. Deribit's own initial margin on the perpetual (a few percent) stays far under
B ÷ 5. A slice too small for one contract has 0 contracts and the margin of one contract, so
the constitution refuses it (C2) with the figures, rather than the bot rounding it up.
"""

import math
from dataclasses import dataclass

from agentic_daytrade_lab.trading.entries import SliceSize

CONTRACT_USD = 10.0  # BTC-PERPETUAL's contract
EPSILON = 1e-9


@dataclass(frozen=True)
class Sizing:
    b: float | None  # the day's B from the books; None: no book today
    slices: int
    leverage: float
    contract: float = CONTRACT_USD

    def slice(self) -> SliceSize:
        """B ÷ slices of margin as contracts, and the margin they use at the leverage."""
        if self.b is None or self.b <= 0:
            return SliceSize(amount=0.0, margin=self.contract / self.leverage)
        notional = self.b / self.slices * self.leverage
        amount = math.floor(notional / self.contract + EPSILON) * self.contract
        if amount < self.contract:
            return SliceSize(amount=0.0, margin=self.contract / self.leverage)
        return SliceSize(amount=amount, margin=amount / self.leverage)
