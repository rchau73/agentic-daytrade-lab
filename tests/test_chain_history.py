"""The one-time copy of recorded option chains: typed Parquet, one asset, safe to re-run."""

import gzip
from datetime import UTC, date, datetime
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from agentic_daytrade_lab.data.chain_history import import_history, main

SAMPLE = Path(__file__).parent / "fixtures" / "gex" / "recorded_chain_sample.csv"
DAY = "2026-12-17"


def make_source(tmp_path: Path, extra_rows: str = "") -> Path:
    source = tmp_path / "source"
    source.mkdir()
    text = SAMPLE.read_text() + extra_rows
    (source / f"{DAY}.csv.gz").write_bytes(gzip.compress(text.encode()))
    return source


def day_file(root: Path, asset: str = "BTC") -> Path:
    return root / "options_chain" / f"asset={asset}" / f"date={DAY}" / "part.parquet"


def test_a_day_is_copied_and_the_source_is_unchanged(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    before = (source / f"{DAY}.csv.gz").read_bytes()
    root = tmp_path / "data"
    code = main(["import", "--from", str(source), "--root", str(root), "--asset", "BTC"])
    assert code == 0
    table = pq.read_table(day_file(root))
    assert table.num_rows == 6
    assert set(table["underlying"].to_pylist()) == {"BTC"}
    assert all(isinstance(v, float) for v in table["open_interest"].to_pylist())
    assert table["time"][0].as_py() == datetime(2026, 12, 17, 0, 0, 12, tzinfo=UTC)
    assert table["expiry"][0].as_py() == datetime(2026, 12, 18, 8, 0, tzinfo=UTC)
    assert table["iv"][0].as_py() == pytest.approx(1.4242)
    assert (source / f"{DAY}.csv.gz").read_bytes() == before
    assert [p.name for p in source.iterdir()] == [f"{DAY}.csv.gz"]


def test_the_summary_names_days_rows_and_range(tmp_path: Path) -> None:
    summary = import_history(make_source(tmp_path), tmp_path / "data", "BTC")
    assert (summary.days, summary.rows) == (1, 6)
    assert (summary.first_day, summary.last_day) == (date(2026, 12, 17), date(2026, 12, 17))
    assert "1 days, 6 rows, 2026-12-17 to 2026-12-17" in str(summary)


def test_only_the_bots_asset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    eth = (
        "2026-12-17T00:00:12Z,ETH-18DEC26-3000-C,ETH,3000,3000,2026-12-18,call,"
        "1,2,1.5,1.5,0.5,0,0,0,0.6,10,68.76\n"
    )
    source = make_source(tmp_path, eth)
    root = tmp_path / "data"
    monkeypatch.setenv("ADL_ASSET", "BTC")
    main(["import", "--from", str(source), "--root", str(root)])
    table = pq.read_table(day_file(root))
    assert table.num_rows == 6
    assert set(table["underlying"].to_pylist()) == {"BTC"}
    assert not day_file(root, "ETH").exists()


def test_rerun_writes_the_same_rows(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    root = tmp_path / "data"
    import_history(source, root, "BTC")
    first = pq.read_table(day_file(root)).to_pylist()
    import_history(source, root, "BTC")
    assert pq.read_table(day_file(root)).to_pylist() == first
    assert len(list(day_file(root).parent.iterdir())) == 1


def test_an_asset_with_no_rows_copies_nothing(tmp_path: Path) -> None:
    summary = import_history(make_source(tmp_path), tmp_path / "data", "SOL")
    assert summary.days == 0
    assert "nothing copied" in str(summary)
    assert not (tmp_path / "data").exists()


def test_odd_file_names_are_skipped(tmp_path: Path) -> None:
    source = make_source(tmp_path)
    (source / "notes.csv.gz").write_bytes(gzip.compress(b"x"))
    assert import_history(source, tmp_path / "data", "BTC").days == 1


def test_a_missing_source_directory_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        main(["import", "--from", str(tmp_path / "nope")])
