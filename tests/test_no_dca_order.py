"""PRD v3.40 (2026-12-27, `decisions/2026-12-27-no-dca-order.md`): the DCA order is removed.

The owner: "I want to remove DCA from the rules today … I need to see 5 slices running." E2-E5
no longer need a better price than the previous fill: a 30-second close in the range and its
edge, short of the stop, with the flow gate go, places the next slice on either side of it.
The scenarios reuse `test_dca_swing_stop`'s build (E1 filled at 45,626.5, the stop 45,462).
"""

from typing import Any

from agentic_daytrade_lab.trading.entries import (
    DEFAULT_SETTINGS,
    NO_SLICE,
    SLICE,
    Build,
    PlaceSlice,
    Step,
    on_close,
)
from tests import test_dca_swing_stop as dca
from tests.test_entries import BUYERS, flow
from tests.test_entries import context as _context


def at_close(build: Build, bar: Any, **settings: Any) -> Step:
    """`on_close` at the candle's end with buyers in the flow, on the default settings."""
    now = bar.end
    return on_close(
        build, bar, flow=flow(now, **BUYERS), context=_context(build, **settings), now=now
    )


def test_the_dca_order_is_off_by_default() -> None:
    assert DEFAULT_SETTINGS.dca_order is False
    assert DEFAULT_SETTINGS.version == "2026-12-27-gate-1.2-slip-10"


def test_e2_is_placed_above_the_previous_fill_in_the_trades_favour() -> None:
    """Given E1 filled at 45,626.5, when a 30-second candle closes at 45,646.5 with buyers in
    the flow, then E2's buy-stop is placed at 45,646.5 with the trade's stop (no DCA refusal)."""
    build = dca.e1_filled_at(45_626.5)
    higher = at_close(build, dca.candle(build.decided_at, 1, 45_646.5))
    assert dca.placed(higher) == [PlaceSlice(1, 2, "buy", dca.AMOUNT, 45_646.5, 45_656.5, 45_462.0)]
    assert [e.kind for e in higher.events] == [SLICE]


def test_the_2026_12_18_order_still_refuses_it_when_asked() -> None:
    """The option kept for the comparison replays: `dca_order=True` is the old rule."""
    build = dca.e1_filled_at(45_626.5)
    higher = at_close(build, dca.candle(build.decided_at, 1, 45_646.5), dca_order=True)
    assert higher.commands == ()
    assert [e.kind for e in higher.events] == [NO_SLICE]
    assert "(DCA)" in higher.events[0].reason


def test_a_lower_close_still_places_e2() -> None:
    """Below the previous fill works as before: the new rule only adds the other side."""
    build = dca.e1_filled_at(45_626.5)
    lower = at_close(build, dca.candle(build.decided_at, 1, 45_610.0))
    assert dca.placed(lower) == [PlaceSlice(1, 2, "buy", dca.AMOUNT, 45_610.0, 45_620.0, 45_462.0)]
