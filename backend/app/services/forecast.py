"""Cautious 10K projection using Riegel distance scaling (moved unchanged from v0.1 analytics)."""
from __future__ import annotations

from datetime import date
from statistics import median
from typing import Any

RIEGEL_EXPONENT = 1.06


def _project(seconds: float, distance_m: float) -> float:
    return seconds * (10000 / distance_m) ** RIEGEL_EXPONENT


def run_forecast(activities: list[dict[str, Any]], results: list[dict[str, Any]], garmin_10k: float | None, today: date) -> dict[str, Any]:
    recent_runs = [
        a for a in activities
        if a["sport"] == "Run" and (a.get("distance_meters") or 0) >= 3000 and a.get("duration_seconds")
        and (today - date.fromisoformat(a["start_date"])).days <= 365
    ]
    source = "race_results"
    evidence: list[dict[str, Any]] = []
    projections: list[float] = []
    for result in results:
        try:
            age = (today - date.fromisoformat(result["event_date"])).days
            distance, seconds = float(result["distance_meters"]), float(result["time_seconds"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= age <= 730 and distance >= 3000 and seconds > 0:
            projections.append(_project(seconds, distance))
            evidence.append({"date": result["event_date"], "label": result.get("label", "Race / time trial"),
                             "distance_km": round(distance / 1000, 2), "time_seconds": round(seconds), "source": "result"})
    if not projections and len(recent_runs) >= 5:
        source = "training_runs"
        for run in recent_runs:
            evidence.append({"date": run["start_date"], "label": run.get("name", "Run"),
                             "distance_km": round(run["distance_meters"] / 1000, 2),
                             "time_seconds": round(run["duration_seconds"]), "source": "training"})
        # Fastest projected efforts are the closest to maximal; training runs rarely are.
        evidence = sorted(evidence, key=lambda x: _project(x["time_seconds"], x["distance_km"] * 1000))[:5]
        projections = [_project(x["time_seconds"], x["distance_km"] * 1000) for x in evidence]
    estimate = median(projections) if projections else None
    if estimate is None:
        confidence = "Not enough evidence"
        low = high = None
        explanation = "Add at least five recent runs of 3 km or longer, or log a race/time trial, to get a cautious projection."
    else:
        spread = (max(projections) - min(projections)) / estimate if len(projections) > 1 else 0.2
        confidence = "Moderate" if len(projections) >= 3 and spread <= 0.18 and source == "race_results" else "Low"
        uncertainty = max(0.06, min(0.2, spread / 2 + (0.04 if source == "training_runs" else 0.02)))
        low, high = estimate * (1 - uncertainty), estimate * (1 + uncertainty)
        explanation = (
            "Riegel distance scaling (exponent 1.06) applied to your logged race/time-trial results; the range reflects disagreement between results and is not a guarantee."
            if source == "race_results" else
            "Riegel distance scaling applied to recent run activities. Training runs may not be maximal efforts, so confidence is low; record a race or time trial for a better calibration."
        )
    return {
        "available": estimate is not None,
        "estimate_seconds": round(estimate) if estimate is not None else None,
        "low_seconds": round(low) if low is not None else None,
        "high_seconds": round(high) if high is not None else None,
        "garmin_seconds": round(garmin_10k * 60) if garmin_10k else None,
        "confidence": confidence,
        "method": source if estimate is not None else None,
        "evidence_count": len(projections),
        "evidence": evidence,
        "explanation": explanation,
    }
