"""The flow state every second, in shadow (#325): the issue's two scenarios, a spike, the parts.

Pure: seconds built here, fixed times, no store, no clock."""

from datetime import UTC, datetime, timedelta

from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.trading.flow_state import (
    DEFAULT_FLOW_STATE,
    BookSecond,
    FlowStateTracker,
    Second,
    risk_return,
    second_from_row,
)

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
S = timedelta(seconds=1)
QUIET = 20_000.0  # each side's aggression in a quiet second, USD


def feed(tracker: FlowStateTracker, seconds: list[Second]) -> None:
    for second in seconds:
        tracker.add(second)


def quiet(start: datetime, n: int, price: float, book: BookSecond | None = None) -> list[Second]:
    return [Second(start + k * S, QUIET, QUIET, price, book) for k in range(n)]


def test_absorption_against_a_short_is_turning_or_against_with_absorption_in_its_evidence() -> None:
    """Given a short is open and the last 15 s show net selling aggression, and the price rose
    10 points in those 15 s while the bid refilled: "turning" or "against", absorption shown."""
    tracker = FlowStateTracker()
    feed(tracker, quiet(T0, 30, 49_800.0))
    refill = BookSecond(  # bids added and sells held at the bid: the bid refills
        bid_added=60_000.0, bid_pulled=0.0, ask_added=0.0, ask_pulled=5_000.0,
        bid_absorption=45_000.0, ask_absorption=0.0,
    )  # fmt: skip
    start = T0 + 30 * S
    rising = [
        Second(start + k * S, 10_000.0, 60_000.0, 49_800.0 + (k + 1) * 10 / 15, refill)
        for k in range(15)
    ]
    feed(tracker, rising)
    state = tracker.state("sell")
    assert state is not None
    assert state.state in ("turning", "against")
    assert state.absorption
    assert any(e.startswith("absorption") for e in state.evidence)
    assert any("bids held" in e for e in state.evidence)  # the DOM's absorption too
    assert state.dom_bias is not None and state.dom_bias < 0  # bids added: against a short
    # the same seconds read for a long are not against it
    long = tracker.state("buy")
    assert long is not None and long.state in ("for", "neutral")


def test_a_tie_is_not_for_us() -> None:
    """Given decayed sell 876,159 and buy 874,337 with no price progress: "neutral"."""
    tracker = FlowStateTracker()
    per_second_sell, per_second_buy = 876_159.0 / 30, 874_337.0 / 30
    feed(
        tracker,
        [Second(T0 + k * S, per_second_buy, per_second_sell, 49_429.0) for k in range(45)],
    )
    for direction in ("sell", "buy"):
        state = tracker.state(direction)  # type: ignore[arg-type]
        assert state is not None and state.state == "neutral", state
        assert any(e.startswith("no push") for e in state.evidence)


def test_one_big_candle_with_no_follow_through_is_not_against_and_fades() -> None:
    """A one-second burst of buying lifts the price 30 points, then nothing follows: for a short
    it is a spike, held at "turning" (never "against"), and neutral once it left the window."""
    tracker = FlowStateTracker()
    feed(tracker, quiet(T0, 30, 49_800.0))
    spike_at = T0 + 30 * S
    tracker.add(Second(spike_at, 2_000_000.0, 20_000.0, 49_830.0))
    states = []
    for k in range(1, 20):
        tracker.add(Second(spike_at + k * S, QUIET, QUIET, 49_830.0))
        state = tracker.raw("sell")
        assert state is not None
        states.append(state)
        assert state.state != "against", (k, state)
        assert not state.against_growing
    assert states[0].spike and states[0].state == "turning"
    assert any(e.startswith("spike") for e in states[0].evidence)
    final = tracker.state("sell")
    assert final is not None and final.state == "neutral"


def test_selling_that_follows_through_against_a_long_is_against_and_growing() -> None:
    """Sellers on most seconds, more each second, the price falling: against a long, growing."""
    tracker = FlowStateTracker()
    feed(tracker, quiet(T0, 30, 50_000.0))
    price = 50_000.0
    for k in range(20):
        price -= 0.5 + k * 0.1
        tracker.add(Second(T0 + (30 + k) * S, QUIET, QUIET + 10_000.0 * (k + 1), price))
    state = tracker.state("buy")
    assert state is not None and state.state == "against"
    assert state.against_growing
    assert any(e.startswith("against and growing") for e in state.evidence)
    short = tracker.state("sell")
    assert short is not None and short.state == "for"


def test_effective_aggression_buying_that_lifts_the_price_is_for_a_long() -> None:
    tracker = FlowStateTracker()
    feed(tracker, quiet(T0, 30, 50_000.0))
    feed(
        tracker,
        [Second(T0 + (30 + k) * S, 70_000.0, 20_000.0, 50_000.0 + k + 1) for k in range(15)],
    )
    state = tracker.state("buy")
    assert state is not None and state.state == "for"
    assert state.effective_usd[1] > 0 and not state.absorption


def test_a_change_must_hold_three_seconds_before_it_is_the_state() -> None:
    tracker = FlowStateTracker()
    feed(tracker, quiet(T0, 30, 50_000.0))
    assert (tracker.state("buy") or tracker.raw("buy")) is not None
    first = tracker.state("buy")
    assert first is not None and first.state == "neutral"
    # one second of heavy selling with the price down 12: this second reads against a long
    tracker.add(Second(T0 + 30 * S, QUIET, 900_000.0, 49_988.0))
    raw = tracker.raw("buy")
    assert raw is not None and raw.state != "neutral"
    confirmed = tracker.state("buy")
    assert confirmed is not None and confirmed.state == "neutral"


def test_missing_seconds_stay_missing_and_give_no_reading() -> None:
    """A gap is not a quiet market: with too few known seconds there is no reading, and after
    a gap longer than a window the windows start again."""
    tracker = FlowStateTracker()
    feed(tracker, quiet(T0, 30, 50_000.0))
    assert tracker.state("buy") is not None
    tracker.add(Second(T0 + 40 * S, QUIET, QUIET, 50_000.0))  # 9 seconds missing
    assert tracker.raw("buy") is None
    tracker.add(Second(T0 + 200 * S, QUIET, QUIET, 50_000.0))  # past every window: start again
    assert tracker.raw("buy") is None and tracker.state("buy") is None


def test_a_row_without_a_book_reads_no_dom_and_no_price() -> None:
    row = FlowRow(
        T0, 1.0, 2.0, -1.0, 0.0, 1, 0.0, 0.0, 0.0, None, 0, 0.0, False, None, None,
        (), (), (), (), 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
    )  # fmt: skip
    second = second_from_row(row)
    assert second.book is None and second.price is None and second.known
    stale = FlowStateTracker()
    feed(stale, quiet(T0, 20, 50_000.0))
    state = stale.state("buy")
    assert state is not None
    assert not state.stale(T0 + 20 * S, DEFAULT_FLOW_STATE)
    assert not state.stale(T0 + 20 * S + timedelta(seconds=1.5), DEFAULT_FLOW_STATE)  # C10: 1.5 s
    assert state.stale(T0 + 20 * S + timedelta(seconds=1.6), DEFAULT_FLOW_STATE)


def test_rows_already_read_are_not_read_twice() -> None:
    tracker = FlowStateTracker()
    rows = [
        FlowRow(
            T0 + k * S,
            1.0,
            1.0,
            0.0,
            0.0,
            1,
            0.0,
            0.0,
            0.0,
            None,
            0,
            0.0,
            True,
            49_999.5,
            50_000.5,
            (),
            (),
            (),
            (),
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
        )
        for k in range(20)
    ]
    assert tracker.add_rows(rows[:15]) == 15
    assert tracker.add_rows(rows) == 5
    assert tracker.last == rows[-1].time


def test_risk_return_left() -> None:
    short = risk_return(49_840.0, "sell", [49_765.0, 49_691.5, 49_401.0, 49_900.0], 49_870.5)
    assert short.target == 49_765.0 and short.reward_pts == 75.0 and short.risk_pts == 30.5
    assert short.ratio is not None and round(short.ratio, 2) == 2.46
    long = risk_return(100.0, "buy", [90.0], 95.0)
    assert long.target is None and long.reward_pts is None and long.ratio is None
    locked = risk_return(100.0, "buy", [110.0], 101.0)  # the stop past the price locks a gain
    assert locked.risk_pts == 0.0 and locked.ratio is None
    assert risk_return(100.0, "buy", [], None).data()["rr"] is None
