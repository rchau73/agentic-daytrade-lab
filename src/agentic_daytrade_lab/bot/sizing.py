"""A slice's size: B ÷ 5 of notional, in USD contracts of the inverse perpetual (#109, #152).

Since 2026-12-19 (C1, C2) B is already the full trade's notional, sized from the DVOL margin
band at the books (`monitor/books.py`), so a slice is just

    contracts = floor(B / 5 / 10) * 10 USD      (`constitution.slice_amount`)

No leverage multiplies it. A B too small for one contract gives 0, and the entries place
nothing. The drawdown cap (`constitution.cap_slice`) may still make a slice smaller when it is
placed or moved (`entries.py`).
"""

from agentic_daytrade_lab.trading.constitution import ConstitutionConfig, slice_amount
from agentic_daytrade_lab.trading.entries import SliceSize


def slice_size(b: float | None, config: ConstitutionConfig) -> SliceSize:
    """B ÷ 5 as contracts; 0 with no B (no book today, or a book from before #152)."""
    return SliceSize(amount=0.0 if b is None else slice_amount(b, config))
