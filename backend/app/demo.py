from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def synthetic_data() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], float]:
    today = date.today()
    activities: list[dict[str, Any]] = []
    schedule = [(0, "Run", 5400, 7600, 148), (2, "Badminton", 4200, 0, 151), (4, "Run", 3000, 5000, 158), (5, "Football", 5100, 0, 146), (6, "Run", 3600, 5000, 142)]
    for week in range(13):
        for offset, sport, duration, distance, hr in schedule:
            day = today - timedelta(days=week * 7 + ((today.weekday() - offset) % 7))
            if day > today:
                day -= timedelta(days=7)
            jitter = ((week * 23 + offset * 11) % 9 - 4) * 35
            d = distance * (1 + ((week + offset) % 5) * 0.025) if distance else None
            t = max(1200, duration + jitter)
            activities.append({
                "activity_id": f"demo-{day.isoformat()}-{sport}-{week}", "start_date": day.isoformat(), "sport": sport,
                "name": f"{sport} session", "duration_seconds": t, "distance_meters": d,
                "average_hr": hr + (week % 4 - 1), "max_hr": hr + 35, "average_speed": (d / t if d else None),
                "calories": None, "training_effect": None, "raw": {"demo": True},
            })
    metrics = []
    for offset in range(90):
        d = today - timedelta(days=offset)
        metrics.append({
            "metric_date": d.isoformat(), "sleep_seconds": 7 * 3600 + (offset % 5 - 2) * 900,
            "sleep_score": 68 + (offset * 3 % 25), "hrv_ms": 48 + (offset * 7 % 14) - (5 if offset % 13 == 0 else 0),
            "resting_hr": 55 + (offset * 2 % 5), "body_battery": 62 + (offset * 11 % 31),
            "stress": 24 + (offset * 5 % 22), "raw": {"demo": True},
        })
    results = [
        {"event_date": (today - timedelta(days=48)).isoformat(), "distance_meters": 5000, "time_seconds": 1510, "label": "5K time trial"},
        {"event_date": (today - timedelta(days=19)).isoformat(), "distance_meters": 10000, "time_seconds": 3240, "label": "10K race"},
    ]
    return activities, metrics, results, 53.0
