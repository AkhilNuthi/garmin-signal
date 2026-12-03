"""Small-sample inference for the analysis tools, in plain Python (no SciPy).

``pearson_test`` adds a p-value and a 95% interval to a correlation; ``welch_test`` compares two
groups of days (difference, 95% interval, p-value, Hedges' g). Both are for describing one person's
data, so they say how much noise could explain a pattern, not whether anything caused it.
"""
from __future__ import annotations

import math
import statistics


def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the incomplete beta function (modified Lentz)."""
    tiny = 1e-300
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        for num in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                    -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 + num * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + num / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 1e-12:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a, b)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1 - front * _betacf(b, a, 1 - x) / b


def t_two_sided_p(t: float, df: float) -> float:
    """P(|T| >= |t|) for Student's t with ``df`` degrees of freedom."""
    return betainc(df / 2, 0.5, df / (df + t * t))


def t_critical(df: float, alpha: float = 0.05) -> float:
    """The t value whose two-sided p is ``alpha`` (bisection; plenty for a 95% interval)."""
    lo, hi = 0.0, 1000.0
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if t_two_sided_p(mid, df) > alpha else (lo, mid)
    return (lo + hi) / 2


def pearson_test(r: float, n: int) -> dict[str, float | None]:
    """p-value (t test, n - 2 df) and 95% interval (Fisher z) for a correlation ``r`` over ``n`` pairs."""
    out: dict[str, float | None] = {"p_value": None, "ci95_low": None, "ci95_high": None}
    if n < 4:
        return out
    r = max(min(r, 0.999999), -0.999999)
    out["p_value"] = t_two_sided_p(r * math.sqrt((n - 2) / (1 - r * r)), n - 2)
    z, half = math.atanh(r), 1.959964 / math.sqrt(n - 3)
    out["ci95_low"], out["ci95_high"] = math.tanh(z - half), math.tanh(z + half)
    return out


def welch_test(a: list[float], b: list[float]) -> dict[str, float | None] | None:
    """Mean of ``a`` minus mean of ``b`` with Welch's 95% interval and p-value, and Hedges' g. None with < 2 in a group."""
    if len(a) < 2 or len(b) < 2:
        return None
    ma, mb = statistics.fmean(a), statistics.fmean(b)
    va, vb = statistics.variance(a), statistics.variance(b)
    diff = ma - mb
    se2 = va / len(a) + vb / len(b)
    pooled = math.sqrt(((len(a) - 1) * va + (len(b) - 1) * vb) / (len(a) + len(b) - 2))
    g = None
    if pooled:
        g = diff / pooled * (1 - 3 / (4 * (len(a) + len(b)) - 9))
    if not se2:
        return {"diff": diff, "ci95_low": diff, "ci95_high": diff, "p_value": None, "hedges_g": g}
    df = se2 ** 2 / ((va / len(a)) ** 2 / (len(a) - 1) + (vb / len(b)) ** 2 / (len(b) - 1))
    half = t_critical(df) * math.sqrt(se2)
    return {"diff": diff, "ci95_low": diff - half, "ci95_high": diff + half,
            "p_value": t_two_sided_p(diff / math.sqrt(se2), df), "hedges_g": g}


def effect_label(g: float) -> str:
    """Cohen's conventional size words for a standardized difference."""
    size = abs(g)
    return "negligible" if size < 0.2 else "small" if size < 0.5 else "medium" if size < 0.8 else "large"


def evidence_label(p: float | None) -> str:
    """Plain words for a p-value, so the answer doesn't over-read a pattern."""
    if p is None:
        return "not testable"
    return "clear" if p < 0.01 else "some" if p < 0.05 else "weak" if p < 0.1 else "none (could easily be chance)"
