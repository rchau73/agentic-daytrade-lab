"""PRD v3.41 (2026-12-27, `decisions/2026-12-27-gate-margin-and-slip.md`): the flow gate needs
our side at least 1.2x the other side (a near-tie is no-go), and a slice's stop-limit accepts
10 points of slip past its trigger."""

from agentic_daytrade_lab.trading.entries import DEFAULT_SETTINGS, flow_gate
from tests.test_entries import DECIDED, flow


def test_the_settings_are_the_owners() -> None:
    assert DEFAULT_SETTINGS.gate_min_ratio == 1.2
    assert DEFAULT_SETTINGS.limit_offset_ticks * DEFAULT_SETTINGS.tick == 10.0


def test_a_near_tie_is_no_go() -> None:
    """Buyers 1.1x sellers (trade 5994517's near-tie was 0.2 %): no-go for a buy."""
    assert not flow_gate(flow(DECIDED, buy=1.1, sell=1.0), "buy", DECIDED).go


def test_a_clear_margin_is_go() -> None:
    """Buyers 1.3x sellers: go for a buy; the mirror is no-go for a sell."""
    assert flow_gate(flow(DECIDED, buy=1.3, sell=1.0), "buy", DECIDED).go
    assert not flow_gate(flow(DECIDED, buy=1.3, sell=1.0), "sell", DECIDED).go
