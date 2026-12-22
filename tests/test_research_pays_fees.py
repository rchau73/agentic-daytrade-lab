"""#237: the features of "will this trade pay its fees?" are known at the decision, the replay's
filter works, nothing in the bot reads it, and the walk-forward never sees its test month."""

import math
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from agentic_daytrade_lab.research import cycle_label
from agentic_daytrade_lab.research import pays_fees as pf
from agentic_daytrade_lab.research import pays_fees_model as pm
from agentic_daytrade_lab.research.playbook_replay import Series
from agentic_daytrade_lab.research.store import Bars, ResearchStore
from tests.research_bars import START, bars, random_walk
from tests.test_research_playbook_replay import DVOL, DVOL_T, scenario, walls_row

SRC = Path(pf.__file__).resolve().parents[1]
ML = pytest.mark.skipif(not pm.ml_available(), reason="needs the `ml` extra")


def _cut(b: Bars, n: int) -> Bars:
    return b.slice(0, n)


def _same(a: float, b: float) -> bool:
    return (math.isnan(a) and math.isnan(b)) or a == pytest.approx(b, rel=1e-12, abs=1e-12)


def _with_flow(n: int, seed: int) -> Bars:
    rows = random_walk(n, seed)
    rng = np.random.default_rng(seed)
    buy = [r[4] * float(rng.uniform(0.2, 0.8)) for r in rows]
    return bars(rows, start=START - timedelta(days=1), buy=buy)


def test_cutting_the_bars_after_the_moment_leaves_the_bar_features_unchanged() -> None:
    b = _with_flow(3000, 7)  # a day and a bit, so the day's open and the VWAP restart once
    agg = np.ones(len(b), dtype=bool)
    sigma = {START.date() - timedelta(days=1): 2.0, START.date(): 2.5}
    full = pf.bar_features(b, agg, sigma)
    for k in (299, 899, 2879, 2885 + 4, 2999):  # 5-minute closes, the day's change, the end
        if (int(b.t[k]) + 30) % 300:
            continue
        cut = pf.bar_features(_cut(b, k + 1), agg[: k + 1], sigma)
        for name in ("rsi", "body", "crossings"):
            assert _same(float(getattr(full, name)[k]), float(getattr(cut, name)[k])), name
        for side in ("long", "short"):
            f, c = getattr(full, side), getattr(cut, side)
            for field in f.__dataclass_fields__:
                assert _same(float(getattr(f, field)[k]), float(getattr(c, field)[k])), field


def _daily(future: bool) -> pf.Daily:
    day0 = START.date()
    closes = {
        day0 - timedelta(days=i): 40_000.0 + 30 * math.sin(i / 9) * 100 for i in range(1, 260)
    }
    corr_t = [int((START - timedelta(days=2)).timestamp())]
    corr = [0.6]
    dvol_t, dvol = list(DVOL_T), list(DVOL)
    if future:  # the same data plus what came after the moment (02:05, the decision)
        closes |= {day0 + timedelta(days=i): 20_000.0 for i in range(0, 5)}
        corr_t += [int((START + timedelta(hours=h)).timestamp()) for h in (3, 5, 30)]
        corr += [-0.9, -0.9, -0.9]
        dvol_t += [int((START + timedelta(hours=h)).timestamp()) for h in range(2, 30)]
        dvol += [99.0] * 30
    return pf.Daily(
        dvol_t=np.array(dvol_t, dtype=np.int64),
        dvol=np.array(dvol, dtype=np.float64),
        sigma_of={day0: 2.0},
        cycle=cycle_label.labels(closes),
        nasdaq_t=np.array(corr_t, dtype=np.int64),
        nasdaq_corr=np.array(corr, dtype=np.float64),
    )


def _collect(b: Bars, daily: pf.Daily) -> dict[int, pf.Scored]:
    s = Series.of(b, np.isfinite(b.buy))
    ds = pf.hourly_set([walls_row(START)], s, START.date(), START.date())
    ds = replace(ds, dvol_t=DVOL_T, dvol=DVOL)
    col = pf.Collector(ds.features(daily), daily, s.aggressor)
    ds.replay(col, limits=False)
    return col.moments


def test_a_decisions_features_do_not_change_when_the_data_after_it_is_cut() -> None:
    b = scenario(buy_share=0.6)
    full = _collect(b, _daily(future=True))
    assert full, "the dip into the put range is a decision"
    number, m = next(iter(full.items()))
    cut = _collect(_cut(b, m.k + 1), _daily(future=False))
    assert number in cut
    for name, a, c in zip(pf.FEATURES, m.x, cut[number].x, strict=True):
        assert _same(a, c), name
    x = dict(zip(pf.FEATURES, m.x, strict=True))
    assert x["side"] == 1 and x["regime"] == 1 and x["rank"] == 1
    assert x["dvol"] == 50.0  # the hourly candle closed by the decision, not a later one
    assert x["nasdaq_corr30"] == 0.6  # the last US close before the decision
    assert x["stop_bp"] > 0 and x["flow_share"] == pytest.approx(0.6)


def test_a_refused_decision_opens_nothing() -> None:
    s = Series.of(scenario(), np.zeros(len(scenario()), dtype=bool))
    ds = pf.hourly_set([walls_row(START)], s, START.date(), START.date())
    ds = replace(ds, dvol_t=DVOL_T, dvol=DVOL)
    daily = _daily(False)
    col = pf.Collector(ds.features(daily), daily, s.aggressor, lambda at, x: (0.1, False))
    run = ds.replay(col, limits=False)
    assert col.moments and not run.trades
    assert run.decisions and not any(d.opened for d in run.decisions)
    everything = ds.replay(pf.Collector(ds.features(daily), daily, s.aggressor), limits=False)
    assert everything.filled
    rows = pf.rows_of(everything, col.moments)
    assert len(rows) == len(everything.filled) and rows.x.shape[1] == len(pf.FEATURES)


def test_rsi_and_crossings() -> None:
    up = np.arange(30, dtype=np.float64)
    assert pf.rsi(up)[14] == 100.0 and math.isnan(pf.rsi(up)[13])
    zig = np.r_[np.full(25, 100.0), np.tile([110.0, 90.0], 10)]
    assert np.nanmax(pf.crossings(zig)) >= 2
    assert np.nanmax(pf.crossings(np.linspace(100, 200, 60))) == 0


def test_nothing_in_the_bot_the_shadow_or_trading_reads_it() -> None:
    """#237 is read only: no module of `trading/`, `bot/` or `shadow/` imports the model or its
    data, directly or through what it imports."""
    packages = ("trading", "bot", "shadow")
    for folder in packages:
        for file in (SRC / folder).rglob("*.py"):
            text = file.read_text()  # `trading.exits.pays_fees` is the exits' own function
            assert "research.pays_fees" not in text and "pays_fees_model" not in text, file
            assert "import pays_fees" not in text and "lightgbm" not in text, file
    modules = [
        "agentic_daytrade_lab." + ".".join(p.relative_to(SRC).with_suffix("").parts)
        for folder in packages
        for p in sorted((SRC / folder).rglob("*.py"))
    ]
    code = (
        "import importlib, sys\n"
        f"for name in {modules!r}:\n"
        "    importlib.import_module(name.removesuffix('.__init__'))\n"
        "print(any(m.startswith('agentic_daytrade_lab.research.pays_fees') or m in "
        "('lightgbm', 'sklearn', 'shap') for m in sys.modules))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=SRC.parents[1]
    )
    assert out.stdout.strip() == "False"


def test_the_study_says_so_without_the_extra(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(pm, "ml_available", lambda: False)
    assert pm.run(ResearchStore(tmp_path), None) == 1


def test_the_threshold_comes_from_the_training_predictions() -> None:
    p = np.linspace(0, 1, 200)
    bp = np.where(p > 0.7, 5.0, -10.0)  # the top 30 % pays
    t = pm.choose_threshold(p, bp)
    assert t.keep == pytest.approx(0.3) and t.inner_bp == pytest.approx(5.0)
    flat = pm.choose_threshold(p, np.full(200, -3.0))
    assert flat.keep == 1.0 and flat.value == -math.inf  # nothing better: keep everything


# --------------------------------------------------------------------------- with the extra


def _rows(n: int = 900, seed: int = 3) -> pf.Rows:
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(n, len(pf.FEATURES)))
    for name in pf.CATEGORICAL:
        x[:, pf.FEATURES.index(name)] = rng.integers(0, 3, n)
    signal = x[:, pf.FEATURES.index("flow_share")]
    pays = rng.random(n) < 1 / (1 + np.exp(-(2 * signal - 0.5)))
    bp = np.where(pays, 8.0, -12.0) + rng.normal(0, 2, n)
    start = datetime(2026, 9, 1, tzinfo=UTC)
    decided = [start + timedelta(hours=2.4 * i) for i in range(n)]  # about 90 days
    closed = [d + timedelta(hours=3) for d in decided]
    return pf.Rows(x, pays, bp, bp / 10, decided, closed)


@ML
def test_the_walk_forward_trains_on_the_purged_past_only() -> None:
    rows = _rows()
    folds = pm.walk_forward(rows)
    assert [f.month for f in folds] == ["2026-10", "2026-11"]
    for f in folds:
        start = pm.month_start(f.month)
        expected = sum(c < start - timedelta(days=1) for c in rows.closed)
        assert f.n_train == expected
        assert all(pm.month_of(rows.decided[i]) == f.month for i in f.test)
        for kind in pm.KINDS:
            assert pm.auc(rows.pays[f.test], f.p[kind]) > 0.65  # the planted signal is found
            assert f.p[kind].min() > 0 and f.p[kind].max() < 1


@ML
def test_auc_matches_scikit_learn() -> None:
    from sklearn.metrics import roc_auc_score

    rng = np.random.default_rng(1)
    y = rng.random(300) < 0.3
    p = rng.random(300) + y * 0.3
    assert pm.auc(y, p) == pytest.approx(roc_auc_score(y, p))


@ML
def test_the_report_and_its_json_from_a_walk_forward() -> None:
    import json

    from agentic_daytrade_lab.research.playbook_replay import ReplayConfig, Run

    rows = _rows()
    folds = pm.walk_forward(rows)
    empty = Run(ReplayConfig(), [], [], [])
    s = Series.of(scenario(), np.zeros(len(scenario()), dtype=bool))
    ds = pf.hourly_set([walls_row(START)], s, START.date(), START.date())
    res = pm.SetResult(ds, rows, folds, empty, empty, dict.fromkeys(pm.KINDS, empty),
                       dict.fromkeys(pm.KINDS, empty))  # fmt: skip
    o = pm.oos(res)
    assert o["n"] == sum(len(f.test) for f in folds)
    assert o["models"]["lightgbm"]["auc"] > 0.65
    top = o["importance"][0]
    assert top["feature"] == "flow_share" and top["gain_share"] > 0.2  # the planted signal
    text = "\n".join(pm.render_set(res, o))
    assert "AUC" in text and "flow_share" in text
    beats, line = pm.verdict(o)
    assert not beats and "does not beat" in line  # no trade was replayed
    json.dumps(pm._jsonable(o))
