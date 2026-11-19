"""Cautious 10K projection.

* Distance scaling: Riegel's power law T₂ = T₁·(D₂/D₁)^b (Riegel 1981), b = 1.06 by
  default, or the athlete's own exponent fitted on logged results at two or more
  clearly different distances.
* Range: leave-one-out error on the athlete's own results when there are at least
  three; otherwise a stated heuristic based on how much the evidence disagrees.
* Cross-check: the 10K time the Daniels–Gilbert equations give for Garmin's VO₂max.

See docs/methodology/race-forecast.md.
"""
from __future__ import annotations

import math
from datetime import date
from statistics import median
from typing import Any

from .methods import method

TARGET_M = 10_000
RIEGEL_EXPONENT = 1.06
EXPONENT_RANGE = (1.01, 1.15)
MIN_DISTANCE_SPREAD = 1.5  # longest/shortest result distance needed to fit a personal exponent
MIN_BACKTEST_RESULTS = 3
BACKTEST_BAND = (0.03, 0.2)


def riegel(seconds: float, distance_m: float, target_m: float = TARGET_M, exponent: float = RIEGEL_EXPONENT) -> float:
    return seconds * (target_m / distance_m) ** exponent


def fit_exponent(points: list[tuple[float, float]]) -> float | None:
    """Least-squares slope of ln(time) on ln(distance); None unless distances are spread enough."""
    if len(points) < 2:
        return None
    distances = [d for d, _ in points]
    if max(distances) / min(distances) < MIN_DISTANCE_SPREAD:
        return None
    xs = [math.log(d) for d, _ in points]
    ys = [math.log(t) for _, t in points]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / sum((x - mx) ** 2 for x in xs)
    return max(EXPONENT_RANGE[0], min(EXPONENT_RANGE[1], slope))


def leave_one_out_errors(points: list[tuple[float, float]], exponent: float) -> list[float]:
    """Relative error predicting each result from the others."""
    errors = []
    for i, (distance, seconds) in enumerate(points):
        others = [riegel(t, d, distance, exponent) for j, (d, t) in enumerate(points) if j != i]
        errors.append(abs(median(others) - seconds) / seconds)
    return errors


# --- Daniels & Gilbert (1979) ------------------------------------------------------------------

def vo2_cost(velocity_m_min: float) -> float:
    """Oxygen cost (ml/kg/min) of running at a velocity in m/min."""
    return -4.60 + 0.182258 * velocity_m_min + 0.000104 * velocity_m_min ** 2


def sustainable_fraction(minutes: float) -> float:
    """Fraction of VO₂max sustainable for a race lasting ``minutes``."""
    return 0.8 + 0.1894393 * math.exp(-0.012778 * minutes) + 0.2989558 * math.exp(-0.1932605 * minutes)


def daniels_time(vo2max: float, distance_m: float = TARGET_M) -> float | None:
    """Race time in seconds where the cost of the pace equals the sustainable share of VO₂max."""
    if not vo2max or vo2max <= 0:
        return None
    lo, hi = 1.0, 600.0  # minutes
    def gap(t: float) -> float:
        return vo2_cost(distance_m / t) - vo2max * sustainable_fraction(t)
    if gap(lo) < 0 or gap(hi) > 0:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if gap(mid) > 0 else (lo, mid)
    return (lo + hi) / 2 * 60


# --- forecast -----------------------------------------------------------------------------------

def run_forecast(activities: list[dict[str, Any]], results: list[dict[str, Any]], garmin_10k: float | None, today: date,
                 vo2max: float | None = None) -> dict[str, Any]:
    recent_runs = [
        a for a in activities
        if a["sport"] == "Run" and (a.get("distance_meters") or 0) >= 3000 and a.get("duration_seconds")
        and (today - date.fromisoformat(a["start_date"])).days <= 365
    ]
    source = "race_results"
    evidence: list[dict[str, Any]] = []
    points: list[tuple[float, float]] = []
    for result in results:
        try:
            age = (today - date.fromisoformat(result["event_date"])).days
            distance, seconds = float(result["distance_meters"]), float(result["time_seconds"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= age <= 730 and distance >= 3000 and seconds > 0:
            points.append((distance, seconds))
            evidence.append({"date": result["event_date"], "label": result.get("label", "Race / time trial"),
                             "distance_km": round(distance / 1000, 2), "time_seconds": round(seconds), "source": "result"})
    personal = fit_exponent(points)
    exponent = personal or RIEGEL_EXPONENT
    projections = [riegel(t, d, exponent=exponent) for d, t in points]
    if not projections and len(recent_runs) >= 5:
        source = "training_runs"
        for run in recent_runs:
            evidence.append({"date": run["start_date"], "label": run.get("name", "Run"),
                             "distance_km": round(run["distance_meters"] / 1000, 2),
                             "time_seconds": round(run["duration_seconds"]), "source": "training"})
        # Fastest projected efforts are the closest to maximal; training runs rarely are.
        evidence = sorted(evidence, key=lambda x: riegel(x["time_seconds"], x["distance_km"] * 1000))[:5]
        projections = [riegel(x["time_seconds"], x["distance_km"] * 1000) for x in evidence]
    estimate = median(projections) if projections else None
    band_source = None
    if estimate is None:
        confidence = "Not enough evidence"
        low = high = None
        explanation = "Add at least five recent runs of 3 km or longer, or log a race/time trial, to get a cautious projection."
    else:
        spread = (max(projections) - min(projections)) / estimate if len(projections) > 1 else 0.2
        if source == "race_results" and len(points) >= MIN_BACKTEST_RESULTS:
            uncertainty = max(BACKTEST_BAND[0], min(BACKTEST_BAND[1], max(leave_one_out_errors(points, exponent))))
            band_source = "backtest"
        else:
            uncertainty = max(0.06, min(0.2, spread / 2 + (0.04 if source == "training_runs" else 0.02)))
            band_source = "heuristic"
        confidence = "Moderate" if len(projections) >= 3 and spread <= 0.18 and source == "race_results" else "Low"
        low, high = estimate * (1 - uncertainty), estimate * (1 + uncertainty)
        exponent_text = f"your own exponent {exponent:.3f}, fitted on your results" if personal else f"exponent {RIEGEL_EXPONENT}"
        explanation = (
            f"Riegel distance scaling ({exponent_text}) applied to your logged race/time-trial results; "
            + ("the range is the worst leave-one-out error on those results." if band_source == "backtest"
               else "the range reflects disagreement between results and is not a guarantee.")
            if source == "race_results" else
            "Riegel distance scaling applied to recent run activities. Training runs may not be maximal efforts, so confidence is low; record a race or time trial for a better calibration."
        )
    vo2_seconds = daniels_time(vo2max) if vo2max else None
    return {
        "available": estimate is not None,
        "estimate_seconds": round(estimate) if estimate is not None else None,
        "low_seconds": round(low) if low is not None else None,
        "high_seconds": round(high) if high is not None else None,
        "garmin_seconds": round(garmin_10k * 60) if garmin_10k else None,
        "confidence": confidence,
        "method": source if estimate is not None else None,
        "exponent": round(exponent, 3),
        "exponent_source": "personal" if personal else "riegel",
        "band_source": band_source,
        "vo2max_check": {
            "vo2max": vo2max, "seconds": round(vo2_seconds),
            "agrees": (low <= vo2_seconds <= high) if estimate is not None else None,
        } if vo2_seconds else None,
        "evidence_count": len(projections),
        "evidence": evidence,
        "explanation": explanation,
        "methodology": method("race_forecast"),
    }
