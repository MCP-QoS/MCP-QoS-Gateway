"""
Statistics for the MCP-QoS evaluation — the rigor layer under every figure/table.

Non-parametric throughout: latency distributions are heavy-tailed and non-normal, so we
report medians/percentiles with *bootstrap* confidence intervals, compare policies with the
Mann-Whitney U test, and quantify effect size with Cliff's delta. These are valid on a
single measured run (they characterise the empirical distribution); the multi-rep runner
(experiments/repeat.py) layers across-run variance on top for the final paper numbers.

    from analysis.stats import percentile_ci, mann_whitney, cliffs_delta, cliff_magnitude
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import stats as _sps


# ── Bootstrap confidence intervals ──────────────────────────────────────────────

def percentile_ci(samples, q: float = 99.0, n_boot: int = 2000,
                  ci: float = 0.95, seed: int = 0) -> tuple[float, float, float]:
    """(point, lo, hi) — the q-th percentile with a bootstrap CI.

    Resamples the observations with replacement n_boot times and recomputes the
    percentile; the CI is the empirical [ci] interval of those bootstrap percentiles.
    """
    s = np.asarray(samples, dtype=float)
    s = s[np.isfinite(s)]
    if s.size == 0:
        return (float("nan"), float("nan"), float("nan"))
    point = float(np.percentile(s, q))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, s.size, size=(n_boot, s.size))
    boots = np.percentile(s[idx], q, axis=1)
    lo, hi = np.percentile(boots, [(1 - ci) / 2 * 100, (1 + ci) / 2 * 100])
    return point, float(lo), float(hi)


def mean_ci(samples, n_boot: int = 2000, ci: float = 0.95,
            seed: int = 0) -> tuple[float, float, float]:
    """(mean, lo, hi) — bootstrap CI for the mean."""
    s = np.asarray(samples, dtype=float)
    s = s[np.isfinite(s)]
    if s.size == 0:
        return (float("nan"), float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, s.size, size=(n_boot, s.size))
    boots = s[idx].mean(axis=1)
    lo, hi = np.percentile(boots, [(1 - ci) / 2 * 100, (1 + ci) / 2 * 100])
    return float(s.mean()), float(lo), float(hi)


def mean_t_ci(samples, ci: float = 0.95) -> tuple[float, float, float]:
    """(mean, lo, hi) — Student-t CI for the mean of a small sample (e.g. N=5 reps)."""
    s = np.asarray(samples, dtype=float)
    s = s[np.isfinite(s)]
    n = s.size
    if n == 0:
        return (float("nan"), float("nan"), float("nan"))
    m = float(s.mean())
    if n == 1:
        return (m, m, m)
    se = s.std(ddof=1) / np.sqrt(n)
    h = float(_sps.t.ppf((1 + ci) / 2, n - 1) * se)
    return m, m - h, m + h


def proportion_ci(k: int, n: int, ci: float = 0.95) -> tuple[float, float, float]:
    """(p_hat, lo, hi) — Wilson-score CI for a proportion (e.g. SLO compliance = ok/total)."""
    if n == 0:
        return (float("nan"), float("nan"), float("nan"))
    z = _sps.norm.ppf((1 + ci) / 2)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z / denom) * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return p, float(max(0.0, centre - half)), float(min(1.0, centre + half))


# ── Comparisons ─────────────────────────────────────────────────────────────────

def mann_whitney(a, b) -> tuple[float, float]:
    """Two-sided Mann-Whitney U (rank-sum). Returns (U, p_value).

    Tests whether one distribution is stochastically shifted from the other — the right
    test for "is policy X's latency significantly different from Y's" on non-normal data.
    """
    a = np.asarray(a, dtype=float); b = np.asarray(b, dtype=float)
    a = a[np.isfinite(a)]; b = b[np.isfinite(b)]
    if a.size == 0 or b.size == 0:
        return (float("nan"), float("nan"))
    u, p = _sps.mannwhitneyu(a, b, alternative="two-sided")
    return float(u), float(p)


def cliffs_delta(a, b) -> float:
    """Cliff's delta effect size in [-1, 1]: P(a>b) - P(a<b).

    δ<0 means `a` tends to be *smaller* (e.g. QoS latencies below baseline). Derived from
    the Mann-Whitney U1 statistic (ties cancel): δ = 2·U1/(n1·n2) − 1.
    """
    a = np.asarray(a, dtype=float); b = np.asarray(b, dtype=float)
    a = a[np.isfinite(a)]; b = b[np.isfinite(b)]
    n1, n2 = a.size, b.size
    if n1 == 0 or n2 == 0:
        return float("nan")
    u1, _ = _sps.mannwhitneyu(a, b, alternative="two-sided")
    return float(2.0 * u1 / (n1 * n2) - 1.0)


def cliff_magnitude(delta: float) -> str:
    """Romano et al. thresholds for |Cliff's delta|."""
    ad = abs(delta)
    if not np.isfinite(ad):
        return "n/a"
    if ad < 0.147:
        return "negligible"
    if ad < 0.330:
        return "small"
    if ad < 0.474:
        return "medium"
    return "large"


def mape(pred, meas) -> float:
    """Mean absolute percentage error (the gate metric for model/sim validation)."""
    pred = np.asarray(pred, dtype=float); meas = np.asarray(meas, dtype=float)
    mask = np.isfinite(pred) & np.isfinite(meas) & (meas != 0)
    if not mask.any():
        return float("nan")
    return float(np.mean(np.abs(pred[mask] - meas[mask]) / np.abs(meas[mask])) * 100.0)


# ── A tidy comparison record for tables ─────────────────────────────────────────

@dataclass
class Comparison:
    label: str
    a_p99: float
    b_p99: float
    u: float
    p: float
    delta: float

    @property
    def magnitude(self) -> str:
        return cliff_magnitude(self.delta)

    @property
    def significant(self) -> bool:
        return np.isfinite(self.p) and self.p < 0.05


def compare(a, b, label: str = "") -> Comparison:
    """p99 of each group + Mann-Whitney U/p + Cliff's delta, packaged for reporting."""
    u, p = mann_whitney(a, b)
    return Comparison(
        label=label,
        a_p99=percentile_ci(a, 99)[0],
        b_p99=percentile_ci(b, 99)[0],
        u=u, p=p, delta=cliffs_delta(a, b),
    )


def stars(p: float) -> str:
    """Significance stars for figure annotations."""
    if not np.isfinite(p):
        return "n/a"
    if p < 1e-3:
        return "***"
    if p < 1e-2:
        return "**"
    if p < 5e-2:
        return "*"
    return "ns"
