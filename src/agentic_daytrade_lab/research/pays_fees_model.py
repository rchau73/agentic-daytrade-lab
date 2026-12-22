"""#237 (E5, M10's seed): will this trade pay its fees? LightGBM, walk-forward, against today's
rule and a logistic regression.

Needs the optional `ml` extra (`pip install -e ".[ml]"`: LightGBM, scikit-learn, SHAP); they are
imported inside the functions, so the package and its CLI load without them. On macOS LightGBM
needs an OpenMP runtime (`brew install libomp`, or scikit-learn's own copy on
`DYLD_LIBRARY_PATH`).

**The question.** At each decision of the playbook replay that opens a trade (`pays_fees`), is
the trade's net result after fees > 0? Also a regression on its net R.

**Walk-forward by month, never shuffled.** For each test month, the models are fitted on the
trades *closed* at least one day (the purge) before the month starts, and predict the month. A
month is tested only when at least `MIN_TRAIN` trades are behind it. Fixed settings, chosen before
the run and never tuned on a test month: LightGBM with depth 4 (15 leaves, 200 trees, learning
rate 0.03, at least 30 trades a leaf, 80 % row and column sampling, balanced class weights, one
thread); a logistic regression (balanced, L2 at the default strength) on the same features
(standardised, the codes one-hot, missing values the training median plus a missing flag). With
balanced weights the raw score is not a probability; it is shifted back to the training window's
base rate (prior correction: odds x base odds), so the reliability table can be read.

**The threshold, from the training window only.** The training trades are cut into
`INNER_BLOCKS` blocks in time; each block after the first is predicted by a model fitted on the
blocks before it (the same purge). On those predictions, keep fractions 100 / 80 / 60 / 50 / 40 /
30 / 20 / 10 % (the threshold is that quantile) are compared by the net bp per kept trade (at
least `MIN_KEEP` trades); the best is the month's threshold, applied unchanged to the month.

**Out of sample** (the test months pooled): AUC, Brier score and a reliability table; the money:
(a) *from today's trades*: today's trades in the test months, kept when p >= the month's
threshold; (b) *the replay with the filter*: the playbook replayed with the model asked at each
decision (a refused decision opens nothing, so a later one may open instead), C3-C5 out of the
way (net bp per trade, count) and with them (the account: days, % of B, days at C3, C4, C5).
Feature importance: LightGBM's gain (summed over the months' models) and SHAP (mean |value| on
the out-of-sample trades, each month's model on its month).

Read only: nothing in `trading/`, `bot/` or `shadow/` imports this (a test checks).
"""

import json
import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.research import pays_fees as pf
from agentic_daytrade_lab.research.playbook_replay import Run
from agentic_daytrade_lab.research.store import Finding, ResearchStore, finding, write_report

PURGE = timedelta(days=1)
MIN_TRAIN = 150
INNER_BLOCKS = 4
MIN_INNER_FIT = 60
KEEP = (1.0, 0.8, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1)
MIN_KEEP = 30
SEED = 237
BOOT = 2000
KINDS = ("logistic", "lightgbm")
LGBM_PARAMS: dict[str, Any] = {
    "max_depth": 4,
    "num_leaves": 15,
    "n_estimators": 200,
    "learning_rate": 0.03,
    "min_child_samples": 30,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "class_weight": "balanced",
    "n_jobs": 1,
    "random_state": SEED,
    "verbose": -1,
}


def ml_available() -> bool:
    """The `ml` extra is installed and loads (LightGBM also needs OpenMP at import)."""
    try:
        import lightgbm  # noqa: F401
        import shap  # noqa: F401
        import sklearn  # noqa: F401
    except (ImportError, OSError):
        return False
    return True


# --------------------------------------------------------------------------- the models


@dataclass
class Fitted:
    kind: str
    model: Any
    base_rate: float

    def predict(self, x: np.ndarray) -> np.ndarray:
        """p(pays its fees), shifted from the balanced weights' 50 % back to the base rate."""
        raw = np.clip(self.model.predict_proba(x)[:, 1], 1e-6, 1 - 1e-6)
        odds = raw / (1 - raw) * self.base_rate / (1 - self.base_rate)
        return np.asarray(odds / (1 + odds), dtype=np.float64)


def make(kind: str) -> Any:
    if kind == "lightgbm":
        from lightgbm import LGBMClassifier

        return LGBMClassifier(**LGBM_PARAMS)
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    cat = [pf.FEATURES.index(c) for c in pf.CATEGORICAL]
    num = [i for i in range(len(pf.FEATURES)) if i not in cat]
    prep = ColumnTransformer(
        [
            (
                "num",
                make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                              StandardScaler()),
                num,
            ),
            (
                "cat",
                make_pipeline(SimpleImputer(strategy="constant", fill_value=-99),
                              OneHotEncoder(handle_unknown="ignore")),
                cat,
            ),
        ]
    )  # fmt: skip
    return make_pipeline(prep, LogisticRegression(class_weight="balanced", max_iter=2000))


def fit(kind: str, x: np.ndarray, y: np.ndarray) -> Fitted:
    model = make(kind)
    model.fit(x, y.astype(int))
    rate = float(np.clip(y.mean(), 0.01, 0.99))
    return Fitted(kind, model, rate)


def fit_r(x: np.ndarray, r: np.ndarray) -> Any:
    """The regression on net R (Huber loss: a few large runners do not steer it)."""
    from lightgbm import LGBMRegressor

    params = {k: v for k, v in LGBM_PARAMS.items() if k != "class_weight"}
    model = LGBMRegressor(objective="huber", alpha=1.0, **params)
    model.fit(x, r)
    return model


# --------------------------------------------------------------------------- walk-forward


def month_of(t: datetime) -> str:
    return t.strftime("%Y-%m")


def month_start(month: str) -> datetime:
    y, m = (int(x) for x in month.split("-"))
    return datetime(y, m, 1, tzinfo=UTC)


def known_before(rows: pf.Rows, at: datetime) -> np.ndarray:
    """The trades closed at least the purge before `at`: their labels were known then."""
    return np.array([c < at - PURGE for c in rows.closed], dtype=bool)


def inner_oof(kind: str, x: np.ndarray, y: np.ndarray, decided: Sequence[datetime],
              closed: Sequence[datetime]) -> np.ndarray:  # fmt: skip
    """Predictions on the training window made only from its own past: `INNER_BLOCKS` blocks in
    time, each after the first predicted by a model of the blocks before it (purged)."""
    n = len(y)
    out = np.full(n, np.nan)
    edges = np.linspace(0, n, INNER_BLOCKS + 1).astype(int)
    for b in range(1, INNER_BLOCKS):
        a, e = edges[b], edges[b + 1]
        if a >= e:
            continue
        start = decided[a]
        train = np.array([c < start - PURGE for c in closed[:a]], dtype=bool)
        if train.sum() < MIN_INNER_FIT or len(set(y[:a][train].tolist())) < 2:
            continue
        m = fit(kind, x[:a][train], y[:a][train])
        out[a:e] = m.predict(x[a:e])
    return out


@dataclass(frozen=True)
class Threshold:
    value: float
    keep: float
    inner_bp: float
    inner_n: int


def choose_threshold(p: np.ndarray, bp: np.ndarray) -> Threshold:
    """The keep fraction whose kept trades had the best net bp per trade (ties: keep more)."""
    ok = np.isfinite(p)
    p, bp = p[ok], bp[ok]
    best = Threshold(-math.inf, 1.0, float(bp.mean()) if len(bp) else math.nan, len(bp))
    for q in KEEP[1:]:
        if len(p) == 0:
            break
        thr = float(np.quantile(p, 1 - q))
        kept = p >= thr
        if kept.sum() < MIN_KEEP:
            continue
        score = float(bp[kept].mean())
        if score > best.inner_bp + 1e-12:
            best = Threshold(thr, q, score, int(kept.sum()))
    return best


@dataclass
class Fold:
    month: str
    n_train: int
    n_test: int
    test: np.ndarray  # indices of the month's trades in the rows
    models: dict[str, Fitted] = field(default_factory=dict)
    thresholds: dict[str, Threshold] = field(default_factory=dict)
    p: dict[str, np.ndarray] = field(default_factory=dict)
    r_pred: np.ndarray | None = None


def walk_forward(rows: pf.Rows) -> list[Fold]:
    months = sorted({month_of(t) for t in rows.decided})
    folds: list[Fold] = []
    for month in months:
        start = month_start(month)
        train = known_before(rows, start)
        test = np.flatnonzero([month_of(t) == month for t in rows.decided])
        y = rows.pays[train]
        if train.sum() < MIN_TRAIN or len(set(y.tolist())) < 2 or len(test) == 0:
            continue
        fold = Fold(month, int(train.sum()), len(test), test)
        xt, bpt = rows.x[train], rows.bp[train]
        decided = [t for t, k in zip(rows.decided, train, strict=True) if k]
        closed = [t for t, k in zip(rows.closed, train, strict=True) if k]
        for kind in KINDS:
            model = fit(kind, xt, y)
            oof = inner_oof(kind, xt, y, decided, closed)
            fold.models[kind] = model
            fold.thresholds[kind] = choose_threshold(oof, bpt)
            fold.p[kind] = model.predict(rows.x[test])
        fold.r_pred = np.asarray(fit_r(xt, rows.r[train]).predict(rows.x[test]), dtype=float)
        folds.append(fold)
    return folds


# --------------------------------------------------------------------------- measures


def auc(y: np.ndarray, p: np.ndarray) -> float:
    """The probability a paying trade scores above a non-paying one (ties: half)."""
    from scipy.stats import rankdata

    pos, neg = int(y.sum()), int((~y).sum())
    if pos == 0 or neg == 0:
        return math.nan
    ranks = rankdata(p)
    return float((ranks[y].sum() - pos * (pos + 1) / 2) / (pos * neg))


def auc_ci(a: float, y: np.ndarray) -> tuple[float, float]:
    """Hanley & McNeil's standard error, 95 %."""
    n1, n0 = int(y.sum()), int((~y).sum())
    if not math.isfinite(a) or n1 == 0 or n0 == 0:
        return (math.nan, math.nan)
    q1, q2 = a / (2 - a), 2 * a * a / (1 + a)
    se = math.sqrt((a * (1 - a) + (n1 - 1) * (q1 - a * a) + (n0 - 1) * (q2 - a * a)) / (n1 * n0))
    return (a - 1.96 * se, a + 1.96 * se)


def reliability(y: np.ndarray, p: np.ndarray, bins: int = 5) -> list[dict[str, Any]]:
    """Predicted vs observed, by quantile bins of p."""
    if len(p) == 0:
        return []
    edges = np.unique(np.quantile(p, np.linspace(0, 1, bins + 1)))
    idx = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, len(edges) - 2)
    out = []
    for b in range(len(edges) - 1):
        m = idx == b
        if m.any():
            out.append({"from": float(edges[b]), "to": float(edges[b + 1]), "n": int(m.sum()),
                        "predicted": float(p[m].mean()),
                        "observed": float(y[m].mean())})  # fmt: skip
    return out


def mean_ci(xs: np.ndarray) -> tuple[float, float, float]:
    if len(xs) == 0:
        return (math.nan, math.nan, math.nan)
    m = float(xs.mean())
    if len(xs) < 2:
        return (m, math.nan, math.nan)
    h = 1.96 * float(xs.std(ddof=1)) / math.sqrt(len(xs))
    return (m, m - h, m + h)


def boot_diff(bp: np.ndarray, kept: np.ndarray) -> tuple[float, float, float]:
    """Net bp per kept trade minus per trade of all, with a 95 % bootstrap CI (trades
    resampled)."""
    if kept.sum() == 0:
        return (math.nan, math.nan, math.nan)
    rng = np.random.default_rng(SEED)
    n = len(bp)
    diffs = []
    for _ in range(BOOT):
        i = rng.integers(0, n, n)
        k = kept[i]
        if k.sum() == 0:
            continue
        diffs.append(float(bp[i][k].mean() - bp[i].mean()))
    d = float(bp[kept].mean() - bp.mean())
    lo, hi = np.quantile(diffs, [0.025, 0.975]) if diffs else (math.nan, math.nan)
    return (d, float(lo), float(hi))


@dataclass(frozen=True)
class Money:
    n: int
    win: float
    bp: float
    bp_lo: float
    bp_hi: float
    total_bp: float
    r: float

    @staticmethod
    def of(bp: np.ndarray, r: np.ndarray) -> "Money":
        m, lo, hi = mean_ci(bp)
        return Money(
            n=len(bp),
            win=float((bp > 0).mean()) if len(bp) else math.nan,
            bp=m,
            bp_lo=lo,
            bp_hi=hi,
            total_bp=float(bp.sum()),
            r=float(np.nanmean(r)) if len(r) else math.nan,
        )


@dataclass(frozen=True)
class Account:
    days: int
    mean_pct_b: float
    days_up: int
    at_c3: int
    c4: int
    c5_locked: int
    total_btc: float
    trades: int


def account(run: Run, months: Sequence[str]) -> Account:
    days = [d for d in run.days if d.date.strftime("%Y-%m") in months]
    pnl = [d.pnl_pct_b for d in days if math.isfinite(d.pnl_pct_b)]
    return Account(
        days=len(days),
        mean_pct_b=statistics.fmean(pnl) if pnl else math.nan,
        days_up=sum(x > 0 for x in pnl),
        at_c3=sum(1 for d in days if d.low_pct_b <= -0.45),
        c4=sum(1 for d in days if d.c4),
        c5_locked=sum(1 for d in days if d.c5 and d.trades == 0),
        total_btc=sum(d.pnl_btc for d in days),
        trades=sum(d.trades for d in days),
    )


def run_money(run: Run, months: Sequence[str]) -> Money:
    ts = pf.trades_in(run, months)
    return Money.of(np.array([t.bp for t in ts]), np.array([t.r(pf.CONST) for t in ts]))


# --------------------------------------------------------------------------- one set


@dataclass
class SetResult:
    ds: pf.DecisionSet
    rows: pf.Rows
    folds: list[Fold]
    rule_edge: Run
    rule_account: Run
    filtered_edge: dict[str, Run]
    filtered_account: dict[str, Run]

    @property
    def months(self) -> list[str]:
        return [f.month for f in self.folds]


def deciding(folds: Sequence[Fold], kind: str) -> Any:
    by_month = {f.month: f for f in folds}

    def decide(at: datetime, x: list[float]) -> tuple[float | None, bool]:
        f = by_month.get(month_of(at))
        if f is None:
            return None, True
        p = float(f.models[kind].predict(np.array([x], dtype=np.float64))[0])
        return p, p >= f.thresholds[kind].value

    return decide


def study_set(ds: pf.DecisionSet, daily: pf.Daily) -> SetResult:
    edge, rows = pf.collect(ds, daily)
    folds = walk_forward(rows)
    rule_account = ds.replay(None, limits=True)
    fe: dict[str, Run] = {}
    fa: dict[str, Run] = {}
    bf = ds.features(daily)
    for kind in KINDS:
        for limits, out in ((False, fe), (True, fa)):
            col = pf.Collector(bf, daily, ds.series.aggressor, deciding(folds, kind))
            out[kind] = ds.replay(col, limits=limits)
    return SetResult(ds, rows, folds, edge, rule_account, fe, fa)


# --------------------------------------------------------------------------- the numbers


def oos(res: SetResult) -> dict[str, Any]:
    """Everything out of sample for one set, as plain numbers (the JSON and the tables)."""
    rows, folds = res.rows, res.folds
    if not folds:
        return {"months": [], "n": 0}
    idx = np.concatenate([f.test for f in folds])
    y, bp, r = rows.pays[idx], rows.bp[idx], rows.r[idx]
    out: dict[str, Any] = {
        "months": res.months,
        "n": len(idx),
        "base_rate": float(y.mean()),
        "rule": {"static": Money.of(bp, r).__dict__},
        "models": {},
    }
    out["rule"]["replay"] = run_money(res.rule_edge, res.months).__dict__
    out["rule"]["account"] = account(res.rule_account, res.months).__dict__
    for kind in KINDS:
        p = np.concatenate([f.p[kind] for f in folds])
        thr = np.concatenate([np.full(len(f.test), f.thresholds[kind].value) for f in folds])
        kept = p >= thr
        a = auc(y, p)
        brier = float(((p - y) ** 2).mean())
        out["models"][kind] = {
            "auc": a,
            "auc_ci": auc_ci(a, y),
            "brier": brier,
            "brier_base": float(((y.mean() - y) ** 2).mean()),
            "reliability": reliability(y, p),
            "static": Money.of(bp[kept], r[kept]).__dict__,
            "static_vs_rule": boot_diff(bp, kept),
            "replay": run_money(res.filtered_edge[kind], res.months).__dict__,
            "account": account(res.filtered_account[kind], res.months).__dict__,
            "by_quintile": quintiles(p, bp),
            "months": [
                {
                    "month": f.month,
                    "n_train": f.n_train,
                    "n_test": f.n_test,
                    "auc": auc(rows.pays[f.test], f.p[kind]),
                    "keep": f.thresholds[kind].keep,
                    "inner_bp": f.thresholds[kind].inner_bp,
                    "kept": int((f.p[kind] >= f.thresholds[kind].value).sum()),
                    "kept_bp": _mean(rows.bp[f.test][f.p[kind] >= f.thresholds[kind].value]),
                    "all_bp": _mean(rows.bp[f.test]),
                }
                for f in folds
            ],
        }
    rp = np.concatenate([f.r_pred for f in folds if f.r_pred is not None])
    from scipy.stats import spearmanr

    rho = spearmanr(rp, r).statistic if len(rp) > 2 else math.nan
    pos = rp > 0
    out["regression_r"] = {
        "spearman": float(rho),
        "pred_positive": Money.of(bp[pos], r[pos]).__dict__,
        "by_quintile": quintiles(rp, bp),
    }
    out["importance"] = importance(res)
    return out


def _mean(x: np.ndarray) -> float:
    return float(x.mean()) if len(x) else math.nan


def quintiles(score: np.ndarray, bp: np.ndarray) -> list[dict[str, float]]:
    """Net bp per trade by quintile of the score (lowest first): does a higher score pay more?"""
    if len(score) < 5:
        return []
    order = np.argsort(score, kind="stable")
    out = []
    for q, part in enumerate(np.array_split(order, 5)):
        out.append({"quintile": q + 1, "n": len(part), "bp": _mean(bp[part]),
                    "win": float((bp[part] > 0).mean())})  # fmt: skip
    return out


def importance(res: SetResult) -> list[dict[str, Any]]:
    """LightGBM's gain summed over the months' models (share of the total) and SHAP's mean
    |value| on each month's own test trades (pooled)."""
    import shap

    gain = np.zeros(len(pf.FEATURES))
    shaps: list[np.ndarray] = []
    for f in res.folds:
        m = f.models["lightgbm"].model
        gain += m.booster_.feature_importance(importance_type="gain")
        values = shap.TreeExplainer(m).shap_values(res.rows.x[f.test])
        if isinstance(values, list):  # older SHAP: one array per class
            values = values[1]
        values = np.asarray(values)
        if values.ndim == 3:
            values = values[:, :, 1]
        shaps.append(np.abs(values))
    mean_shap = np.concatenate(shaps).mean(axis=0) if shaps else np.zeros(len(pf.FEATURES))
    total = gain.sum() or 1.0
    rows = [
        {"feature": name, "gain_share": float(gain[i] / total), "shap": float(mean_shap[i])}
        for i, name in enumerate(pf.FEATURES)
    ]
    return sorted(rows, key=lambda d: -d["shap"])


# --------------------------------------------------------------------------- the report


def _f(x: float, d: int = 1) -> str:
    return "-" if x is None or not math.isfinite(x) else f"{x:+.{d}f}"


def _money_row(name: str, m: dict[str, Any]) -> str:
    return (
        f"| {name} | {m['n']:,} | {m['win'] * 100:.0f} | {_f(m['bp'])} ({_f(m['bp_lo'])}, "
        f"{_f(m['bp_hi'])}) | {m['total_bp']:+,.0f} | {_f(m['r'], 2)} |"
        if m["n"]
        else f"| {name} | 0 | | | | |"
    )


def _account_row(name: str, a: dict[str, Any]) -> str:
    return (
        f"| {name} | {a['days']} | {a['trades']} | {_f(a['mean_pct_b'], 3)} | {a['days_up']} "
        f"| {a['at_c3']} | {a['c4']} | {a['c5_locked']} | {a['total_btc']:+.5f} |"
    )


MONEY_HEAD = [
    "| | trades | win % | net bp per trade (95 % CI) | total bp | E [R] |",
    "|---|---|---|---|---|---|",
]
ACCOUNT_HEAD = [
    "| | days | trades | mean % of B a day | days up | at C3 (≤ -0.45 %) | C4 reached "
    "| days under C5's lock | total BTC |",
    "|---|---|---|---|---|---|---|---|---|",
]


def render_set(res: SetResult, o: dict[str, Any]) -> list[str]:
    ds = res.ds
    perp = sum(1 for d, s in ds.used.items() if s == "deribit-perp" and ds.first <= d <= ds.last)
    lines = [
        f"### {ds.name}",
        "",
        f"{ds.first} → {ds.last}; {perp} days on the Deribit perpetual (flow), Binance spot "
        f"elsewhere. Today's rule: **{len(res.rows):,} filled trades**, "
        f"{res.rows.pays.mean() * 100:.0f} % paid their fees. Test months (≥ {MIN_TRAIN} closed "
        f"trades behind each): {', '.join(o['months']) or 'none'}; {o['n']:,} trades out of "
        "sample.",
        "",
    ]
    if not o["months"]:
        return [*lines, "Too few trades for a walk-forward.", ""]
    lines += [
        "**Ranking and calibration, out of sample**",
        "",
        "| model | AUC (95 % CI) | Brier | Brier of the base rate |",
        "|---|---|---|---|",
    ]
    for kind in KINDS:
        m = o["models"][kind]
        lo, hi = m["auc_ci"]
        lines.append(f"| {kind} | {m['auc']:.3f} ({lo:.3f}, {hi:.3f}) | {m['brier']:.4f} "
                     f"| {m['brier_base']:.4f} |")  # fmt: skip
    lines += ["", f"Base rate out of sample: {o['base_rate'] * 100:.1f} % of trades paid their "
              "fees.", ""]  # fmt: skip
    lines += ["**Reliability** (quintiles of p; predicted vs observed share that paid)", ""]
    lines += ["| model | bin (p) | n | predicted | observed |", "|---|---|---|---|---|"]
    for kind in KINDS:
        for b in o["models"][kind]["reliability"]:
            lines.append(f"| {kind} | {b['from']:.2f}-{b['to']:.2f} | {b['n']} "
                         f"| {b['predicted'] * 100:.1f} % "
                         f"| {b['observed'] * 100:.1f} % |")  # fmt: skip
    lines += ["", "**Net bp per trade by quintile of p** (lowest p first)", "",
              "| model | Q1 | Q2 | Q3 | Q4 | Q5 |", "|---|---|---|---|---|---|"]  # fmt: skip
    for kind in KINDS:
        qs = o["models"][kind]["by_quintile"]
        lines.append(f"| {kind} | " + " | ".join(f"{_f(q['bp'])} ({q['n']})" for q in qs) + " |")
    qs = o["regression_r"]["by_quintile"]
    lines.append("| LightGBM on net R | " + " | ".join(f"{_f(q['bp'])} ({q['n']})" for q in qs)
                 + " |")  # fmt: skip
    lines += [
        "",
        "**The money, C3-C5 out of the way** (the test months; net of every fee)",
        "",
        *MONEY_HEAD,
        _money_row("today's rule (every decision)", o["rule"]["replay"]),
    ]
    for kind in KINDS:
        lines.append(_money_row(f"{kind}: today's trades with p ≥ threshold",
                                o["models"][kind]["static"]))  # fmt: skip
    for kind in KINDS:
        lines.append(_money_row(f"{kind}: replayed with the filter", o["models"][kind]["replay"]))
    lines.append(
        _money_row("LightGBM on net R: predicted R > 0", o["regression_r"]["pred_positive"])
    )
    lines += ["", "Kept minus all, net bp per trade (today's trades; 95 % bootstrap CI): "
              + "; ".join(f"{k} {_f(o['models'][k]['static_vs_rule'][0])} "
                          f"({_f(o['models'][k]['static_vs_rule'][1])}, "
                          f"{_f(o['models'][k]['static_vs_rule'][2])})" for k in KINDS)
              + ".", ""]  # fmt: skip
    lines += [
        "**The account with C1-C5** (the test months' days)",
        "",
        *ACCOUNT_HEAD,
        _account_row("today's rule", o["rule"]["account"]),
        *(_account_row(f"{k} filter", o["models"][k]["account"]) for k in KINDS),
        "",
        "**By month** (threshold chosen on the training window: the keep fraction and its net "
        "bp there; then the month)",
        "",
        "| model | month | trained on | test trades | AUC | keep (train bp) | kept | kept bp "
        "| all bp |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for kind in KINDS:
        for m in o["models"][kind]["months"]:
            lines.append(
                f"| {kind} | {m['month']} | {m['n_train']} | {m['n_test']} | {m['auc']:.3f} "
                f"| {m['keep'] * 100:.0f} % ({_f(m['inner_bp'])}) | {m['kept']} "
                f"| {_f(m['kept_bp'])} | {_f(m['all_bp'])} |"
            )
    lines += [
        "",
        "Regression on net R (LightGBM, Huber): Spearman rank correlation of predicted vs "
        f"realised R out of sample {o['regression_r']['spearman']:+.3f}.",
        "",
        "**Feature importance** (LightGBM: share of the gain over the months' models; SHAP: "
        "mean |value| on the out-of-sample trades, log-odds), top 12 by SHAP",
        "",
        "| feature | SHAP | gain share |",
        "|---|---|---|",
        *(f"| {d['feature']} | {d['shap']:.3f} | {d['gain_share'] * 100:.1f} % |"
          for d in o["importance"][:12]),
        "",
    ]  # fmt: skip
    return lines


def verdict(o: dict[str, Any]) -> tuple[bool, str]:
    """Beats the baseline when LightGBM's replayed net bp per trade is above both today's rule's
    and the logistic's, and its kept-minus-all CI is above 0."""
    if not o.get("months"):
        return False, "no test month"
    g = o["models"]["lightgbm"]
    lg = o["models"]["logistic"]
    rule = o["rule"]["replay"]["bp"]
    beats = (
        g["replay"]["n"] > 0
        and g["replay"]["bp"] > rule
        and g["replay"]["bp"] > lg["replay"]["bp"]
        and g["static_vs_rule"][1] > 0
    )
    pays = g["replay"]["n"] > 0 and g["replay"]["bp_lo"] > 0
    text = (
        f"LightGBM AUC {g['auc']:.3f} vs logistic {lg['auc']:.3f}; replayed with its filter "
        f"{_f(g['replay']['bp'])} bp a trade (n = {g['replay']['n']}) vs today's rule "
        f"{_f(rule)} (n = {o['rule']['replay']['n']}) and the logistic {_f(lg['replay']['bp'])} "
        f"(n = {lg['replay']['n']}); "
        + ("beats both" if beats else "does not beat the baselines")
        + ("; pays its fees" if pays else "; still does not pay its fees")
    )
    return beats, text


def run(store: ResearchStore, report: Path | None) -> int:
    if not ml_available():
        print('the `ml` extra is missing: pip install -e ".[ml]" (and OpenMP on macOS)')
        return 1
    daily = pf.load_daily(store)
    results: list[tuple[SetResult, dict[str, Any]]] = []
    for make_set in (pf.walls_set, pf.pct_set):
        ds = make_set(store)
        if ds is None:
            continue
        res = study_set(ds, daily)
        results.append((res, oos(res)))
    if not results:
        print("no data: run `adl-research walls-rebuild` and import the 30 s bars first")
        return 1
    lines: list[str] = []
    findings: list[Finding] = []
    summary: dict[str, Any] = {}
    beats_any = False
    for res, o in results:
        lines += render_set(res, o)
        beats, text = verdict(o)
        beats_any = beats_any or beats
        summary[res.ds.key] = text
        if o.get("months"):
            g = o["models"]["lightgbm"]
            findings += [
                finding(f"{res.ds.key}: LightGBM AUC out of sample", g["auc"], "AUC", o["n"],
                        *g["auc_ci"]),
                finding(f"{res.ds.key}: logistic AUC out of sample",
                        o["models"]["logistic"]["auc"], "AUC", o["n"],
                        *o["models"]["logistic"]["auc_ci"]),
                finding(f"{res.ds.key}: today's rule, net bp per trade", o["rule"]["replay"]["bp"],
                        "bp", o["rule"]["replay"]["n"], o["rule"]["replay"]["bp_lo"],
                        o["rule"]["replay"]["bp_hi"]),
                finding(f"{res.ds.key}: LightGBM filter replayed, net bp per trade",
                        g["replay"]["bp"], "bp", g["replay"]["n"], g["replay"]["bp_lo"],
                        g["replay"]["bp_hi"]),
                finding(f"{res.ds.key}: logistic filter replayed, net bp per trade",
                        o["models"]["logistic"]["replay"]["bp"], "bp",
                        o["models"]["logistic"]["replay"]["n"],
                        o["models"]["logistic"]["replay"]["bp_lo"],
                        o["models"]["logistic"]["replay"]["bp_hi"]),
            ]  # fmt: skip
    text = "\n".join(lines)
    print(text)
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    sidecar = {
        "study": "model-pays-fees",
        "title": "Will this trade pay its fees? LightGBM walk-forward vs today's rule (#237)",
        "status": "beats the baseline" if beats_any else "does not beat the baseline",
        "summary": " | ".join(f"{k}: {v}" for k, v in summary.items()),
        "findings": findings,
        "sets": {res.ds.key: _jsonable(o) for res, o in results},
        "settings": {
            "lightgbm": {k: v for k, v in LGBM_PARAMS.items()},
            "purge_days": PURGE.days,
            "min_train": MIN_TRAIN,
            "inner_blocks": INNER_BLOCKS,
            "keep_fractions": list(KEEP),
            "min_keep": MIN_KEEP,
            "features": list(pf.FEATURES),
            "run": datetime.now(UTC).isoformat(timespec="seconds"),
        },
    }
    if report is not None:
        write_report(report, text, sidecar)
    return 0


def _jsonable(x: Any) -> Any:
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_jsonable(v) for v in x]
    if isinstance(x, float | np.floating):
        v = float(x)
        return round(v, 6) if math.isfinite(v) else None
    if isinstance(x, np.integer):
        return int(x)
    if isinstance(x, date):
        return x.isoformat()
    return x
