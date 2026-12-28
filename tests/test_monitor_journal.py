"""The Detail page's day (#154): `GET /api/journal?date=YYYY-MM-DD`, one test per Gherkin
scenario (the server's half), then the others the issue asks for (a missing day, a bad date).

The journal is `fixtures/journal/BTC/2026-12-18.jsonl`, shaped as the bot writes its lines
(`bot/journal.py`, `entries.journal_line`, `playbook.journal_line`): trade 5992083 of
2026-12-18, the long at the put range 45,363.5-45,636.5 decided at the 17:10 BRT candle's close
(20:15 UTC), E1 7,910 USD at 45,626.5, E2 below it (capped by the drawdown left), both stopped
at the 5/5 swing low 45,462; and a "Look to sell" earlier that opened no trade.
"""

import json
import shutil
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.books import BooksStore
from agentic_daytrade_lab.monitor.journal_day import JournalReader, stop_basis
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.trades import TradeJournal
from tests.test_bot import book
from tests.test_monitor import Clock, candles, quiet

FIXTURE = Path(__file__).parent / "fixtures" / "journal" / "BTC" / "2026-12-18.jsonl"
DAY = date(2026, 12, 18)
NOW = datetime(2026, 12, 18, 21, 0, tzinfo=UTC)
TRADE = "5992083"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "journal" / "BTC"
    folder.mkdir(parents=True)
    shutil.copy(FIXTURE, folder / FIXTURE.name)
    return tmp_path


def client_for(root: Path, static: Path | None = None) -> TestClient:
    market = Market("BTC", candles(20, end=NOW), started=NOW)
    service = MarketService(market, quiet, clock=Clock(NOW), trades=TradeJournal(root, "BTC"))
    return TestClient(create_app(service, static_dir=static))


def get_day(client: TestClient, day: str = "2026-12-18") -> dict:  # type: ignore[type-arg]
    response = client.get("/api/journal", params={"date": day})
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_the_decision_s_evidence(root: Path) -> None:
    """Given trade 5992083 of 2026-12-18, when the owner opens Detail for 2026-12-18 and expands
    it, then the "Look to buy" row shows close 45,621.5, the put range 45,363.5-45,636.5,
    positive gamma, the flow gate, EMA 9, SMA 20, RSI and the swing used, and E1 shows buy 7,910
    USD (BTC amount) at 45,626.5 with its stop."""
    with client_for(root) as client:
        day = get_day(client)
    [trade] = day["trades"]
    assert trade["trade_id"] == TRADE and trade["side"] == "buy"
    signal = trade["events"][0]
    assert (signal["kind"], signal["label"]) == ("signal", "Look to buy")
    evidence = signal["evidence"]
    assert evidence["close"] == 45_621.5
    assert (evidence["range_side"], evidence["range_low"], evidence["range_high"]) == (
        "put",
        45_363.5,
        45_636.5,
    )
    assert evidence["regime"] == "positive"
    assert evidence["gate"] is True and evidence["net_volume"] == 213_600.0
    assert (evidence["ema9"], evidence["sma20"], evidence["rsi14"]) == (45_650.2, 45_702.8, 38.6)
    # the swing used: the stop at the 5/5 swing low of 16:50 BRT (19:50 UTC)
    assert evidence["stop"] == 45_462.0 and evidence["stop_basis"] == "swing"
    assert evidence["stop_swing_time"] == "2026-12-18T19:50:00.000Z"
    assert evidence["swing_low"] == 45_462.0

    [e1] = [e for e in trade["events"] if e["label"] == "E1"]
    assert (e1["kind"], e1["side"], e1["price"], e1["amount_usd"]) == (
        "entry",
        "buy",
        45_626.5,
        7_910.0,
    )
    assert e1["amount_btc"] == round(7_910 / 45_626.5, 6)
    assert e1["stop"] == 45_462.0
    assert e1["time"] == "2026-12-18T20:15:30.250Z"


def test_navigation_serves_the_page_on_its_routes(root: Path, tmp_path: Path) -> None:
    """Given the built page, the client-side routes `/detail` and `/performance` get its
    `index.html` (a reload or a link there works); the API and the assets are untouched."""
    static = tmp_path / "dist"
    static.mkdir()
    (static / "index.html").write_text("<!doctype html><title>monitor</title>")
    (static / "app.js").write_text("console.log(1)")
    with client_for(root, static) as client:
        for path in ("/", "/detail", "/performance", "/help", "/help/auto-test-paused"):
            response = client.get(path)
            assert response.status_code == 200 and "monitor" in response.text, path
        assert client.get("/app.js").text == "console.log(1)"
        assert client.get("/nowhere").status_code == 404
        assert get_day(client)["day"] == "2026-12-18"


# --- the trade's figures ------------------------------------------------------------------------


def test_the_trade_s_average_entry_pnl_and_duration_come_from_the_server(root: Path) -> None:
    with client_for(root) as client:
        [trade] = get_day(client)["trades"]
    average = 14_670 / (7_910 / 45_626.5 + 6_760 / 45_560.0)  # harmonic: the inverse perpetual
    gross_btc = 14_670 * (1 / average - 1 / 45_462.0)
    # the fixture's fills carry no fee (journaled before #215): taker 0.05 % of each, in BTC
    fills = [(7_910, 45_626.5), (6_760, 45_560.0), (7_910, 45_462.0), (6_760, 45_462.0)]
    fees_btc = sum(0.0005 * a / p for a, p in fills)
    fees_usd = sum(0.0005 * a for a, _ in fills)
    assert trade["average_entry"] == round(average, 2)
    assert trade["gross_pnl_btc"] == pytest.approx(gross_btc, abs=1e-8)
    assert trade["gross_pnl_usd"] == pytest.approx(gross_btc * 45_462.0, abs=0.01)
    assert trade["fees_btc"] == pytest.approx(fees_btc, abs=1e-8)
    assert trade["fees_source"] == "estimated"
    assert trade["fees_usd"] == pytest.approx(fees_usd, abs=0.01)  # 14.67 USD: 29,340 traded
    assert trade["pnl_btc"] == pytest.approx(gross_btc - fees_btc, abs=1e-8)  # net
    assert trade["pnl_usd"] == pytest.approx(gross_btc * 45_462.0 - fees_usd, abs=0.01)
    assert trade["pnl_usd"] < 0
    assert trade["pnl_b_pct"] == pytest.approx(trade["pnl_usd"] / 39_550 * 100, abs=1e-3)
    assert trade["b"] == 39_550.0
    assert trade["duration_s"] == pytest.approx(24 * 60 + 39.85)
    assert trade["status"] == "closed" and trade["slices"] == 2
    assert (trade["filled_usd"], trade["exited_usd"]) == (14_670.0, 14_670.0)


def test_the_exchange_s_fee_is_used_when_the_fill_carries_it(root: Path) -> None:
    """#215: a fill line with the exchange's `fee` counts that fee (a maker rebate too); one
    without is estimated at the taker rate (maker on an "M" fill), and the trade says which."""
    path = root / "journal" / "BTC" / FIXTURE.name
    lines = []
    for raw in path.read_text().splitlines():
        record = json.loads(raw)
        if record.get("event") == "fill" and record["trade_id"] == "TEST-401":
            record |= {"fee": 0.00008, "fee_currency": "BTC", "liquidity": "T"}
        elif record.get("event") == "fill" and record["trade_id"] == "TEST-402":
            record |= {"liquidity": "M"}  # no fee journaled: the maker rate, 0
        lines.append(json.dumps(record))
    path.write_text("\n".join(lines) + "\n")
    [trade] = JournalReader(root, "BTC").day(DAY, NOW).trades
    stops = 0.0005 * 7_910 / 45_462.0 + 0.0005 * 6_760 / 45_462.0
    assert trade.fees_btc == pytest.approx(0.00008 + 0 + stops, abs=1e-8)
    assert trade.fees_usd == pytest.approx(0.00008 * 45_626.5 + 0.0005 * 14_670, abs=0.01)
    assert trade.fees_source == "mixed"
    assert trade.gross_pnl_btc is not None and trade.pnl_btc is not None
    assert trade.pnl_btc == pytest.approx(trade.gross_pnl_btc - trade.fees_btc, abs=1e-8)


def test_every_fill_with_the_exchange_s_fee_reads_exchange(root: Path) -> None:
    path = root / "journal" / "BTC" / FIXTURE.name
    lines = []
    for raw in path.read_text().splitlines():
        record = json.loads(raw)
        if record.get("event") == "fill":
            record["fee"] = -0.00001  # a rebate on every fill
        lines.append(json.dumps(record))
    path.write_text("\n".join(lines) + "\n")
    [trade] = JournalReader(root, "BTC").day(DAY, NOW).trades
    assert (trade.fees_source, trade.fees_btc) == ("exchange", -0.00004)
    assert trade.gross_pnl_btc is not None and trade.pnl_btc is not None
    assert trade.pnl_btc > trade.gross_pnl_btc  # a rebate adds


def test_one_row_per_event_in_order(root: Path) -> None:
    with client_for(root) as client:
        day = get_day(client)
    [trade] = day["trades"]
    assert [(e["kind"], e["label"]) for e in trade["events"]] == [
        ("signal", "Look to buy"),
        ("entry", "E1"),
        ("stop", "Stop placed"),
        ("refused", "Capped by the drawdown left"),
        ("entry", "E2"),
        ("stop", "Stop placed"),
        ("build", "Build ended"),
        ("exit", "Stop"),
        ("closed", "Trade closed"),
    ]
    stopped = trade["events"][7]
    assert stopped["amount_usd"] == 14_670.0  # both stops of that second, from the fills
    # the signal that opened no trade is a row of its own
    [loose] = day["events"]
    assert (loose["label"], loose["side"], loose["evidence"]["gate"]) == (
        "Look to sell",
        "sell",
        False,
    )
    assert loose["evidence"]["range_side"] == "call"
    assert day["last_line"] == "2026-12-18T20:45:00.000Z"
    assert day["as_of"] == "2026-12-18T21:00:00.000Z"


def strip_evidence(root: Path, only: str | None = None) -> None:
    """The lines as the bot wrote them before #154: no `evidence` on its marks (or on one)."""
    path = root / "journal" / "BTC" / FIXTURE.name
    records = [json.loads(x) for x in path.read_text().splitlines()]
    for record in records:
        if only is None or record.get("label") == only:
            record.pop("evidence", None)
    path.write_text("".join(json.dumps(r) + "\n" for r in records))


def test_b_comes_from_the_day_s_book_when_the_lines_carry_none(root: Path) -> None:
    """A trade journaled before #154 has no `evidence`: its B is the day's book's. Its % of B is
    in BTC (#168): the P&L in BTC over the book's B_btc."""
    strip_evidence(root)
    written = book(DAY, b=40_000.0)
    BooksStore(root).write(written)
    [trade] = JournalReader(root, "BTC", BooksStore(root)).day(DAY, NOW).trades
    assert trade.b == 40_000.0 and written.b_btc is not None
    assert trade.pnl_btc is not None
    assert trade.pnl_b_pct == round(trade.pnl_btc / written.b_btc * 100, 3)
    signal = trade.events[0].evidence
    assert signal is not None and signal.close == 45_621.5 and signal.ema9 is None


def test_a_mark_without_evidence_shows_the_decision_and_the_last_gate(root: Path) -> None:
    strip_evidence(root, only="E1")
    [trade] = JournalReader(root, "BTC").day(DAY, NOW).trades
    [e1] = [e for e in trade.events if e.label == "E1"]
    assert e1.evidence is not None
    assert e1.evidence.gate is True and e1.evidence.net_volume == 213_600.0  # the slice line's
    assert e1.evidence.regime == "positive" and e1.evidence.ema9 is None


# --- the day itself -----------------------------------------------------------------------------


def test_a_day_with_no_file_is_an_empty_day(root: Path) -> None:
    with client_for(root) as client:
        day = get_day(client, "2026-12-17")
    assert day["journal_found"] is True and day["day_found"] is False
    assert day["trades"] == [] and day["events"] == [] and day["last_line"] is None


def test_no_journal_at_all_says_so(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        day = get_day(client)
    assert day["journal_found"] is False and day["trades"] == []


@pytest.mark.parametrize("bad", ["2026-13-01", "18/12/2026", "yesterday", ""])
def test_a_bad_date_is_refused(root: Path, bad: str) -> None:
    with client_for(root) as client:
        assert client.get("/api/journal", params={"date": bad}).status_code == 422
        assert client.get("/api/journal").status_code == 422


def test_a_trade_across_00_00_shows_whole_on_both_days(root: Path) -> None:
    """A trade's lines on the next day (C8) still belong to it; the next day shows it too."""
    path = root / "journal" / "BTC" / FIXTURE.name
    lines = path.read_text().splitlines()
    cut = next(i for i, x in enumerate(lines) if '"event":"build ended"' in x)
    path.write_text("\n".join(lines[:cut]) + "\n")
    (path.parent / "2026-12-19.jsonl").write_text("\n".join(lines[cut:]) + "\n")
    reader = JournalReader(root, "BTC")
    for each in (DAY, date(2026, 12, 19)):
        [trade] = reader.day(each, NOW).trades
        assert trade.status == "closed" and trade.events[-1].label == "Trade closed"


def test_a_line_it_cannot_read_is_skipped(root: Path) -> None:
    path = root / "journal" / "BTC" / FIXTURE.name
    with path.open("a") as text:
        text.write(
            '{"time":"2026-12-18T20:50:00+00:00","event":"mark","kind":"entry","trade":5992083}\n'
        )
        text.write('{"cut short\n')
    [trade] = JournalReader(root, "BTC").day(DAY, NOW).trades
    assert len(trade.events) == 9


def test_the_stop_s_basis() -> None:
    at = datetime(2026, 12, 18, 0, 15, tzinfo=UTC)
    assert stop_basis("stop 45,462 = swing low 23:50 UTC", at) == {
        "stop_basis": "swing",
        "stop_swing_time": datetime(2026, 12, 17, 23, 50, tzinfo=UTC),
    }
    assert (
        stop_basis("stop 45,227 = the edge (no 5-minute swing low known below the close)", at)[
            "stop_basis"
        ]
        == "edge"
    )
    assert stop_basis("the confirming candle's low", at) == {"stop_basis": "other"}
    assert stop_basis(None, at) == {}


def test_the_page_s_fixture_is_what_the_server_sends(root: Path) -> None:
    """`frontend/src/lib/journal.fixture.json` (the page's Vitest and Playwright tests) is this
    day as the server answers it, so the page is tested on the server's real shape."""
    page = Path(__file__).parents[1] / "frontend" / "src" / "lib" / "journal.fixture.json"
    with client_for(root) as client:
        assert get_day(client) == json.loads(page.read_text())
