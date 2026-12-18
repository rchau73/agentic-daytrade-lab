"""The fixtures the stories point at stay readable (#11 and #14 were split around them)."""

import csv
import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def test_gex_golden_has_both_examples():
    golden = json.loads((FIXTURES / "gex" / "gex_golden.json").read_text())
    assert golden["example_a"]["snapshot"]["gamma_flip_found"] is True
    assert golden["example_b_no_flip"]["snapshot"]["gamma_flip_found"] is False


def test_deribit_sample_is_one_expiry():
    rows = json.loads((FIXTURES / "gex" / "deribit_book_summary_btc_0dte.json").read_text())
    expiries = {r["instrument_name"].split("-")[1] for r in rows["result"]}
    assert expiries == {"18DEC26"}


def test_github_samples_parse():
    issue = json.loads((FIXTURES / "github" / "issue_view.json").read_text())
    assert {"number", "title", "body", "labels", "comments"} <= set(issue)
    assert json.loads((FIXTURES / "github" / "issue_list.json").read_text())


def test_recorded_chain_sample_has_the_recorder_columns():
    # An hourly options-chain recording, the format the one-time history copy reads.
    with (FIXTURES / "gex" / "recorded_chain_sample.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert rows and {"strike", "expiry", "option_type", "iv", "open_interest"} <= set(rows[0])
