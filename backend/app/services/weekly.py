"""The weekly report: deterministic facts about last week, told as a short narrative.

``facts`` is plain computation and always available. ``render_template`` turns facts into text
without any model. ``narrate`` asks the configured model to write it, then checks every number
against the facts (``llm.grounding``); if the model invents a number twice, the template is used instead.
"""
from __future__ import annotations

import json
import statistics
from collections import Counter
from datetime import date, timedelta
from typing import Any

from ..observability import logger
from .datasource import DataSource
from .journey import journey_view
from .recovery import recovery_view

BASELINE_DAYS = 60


def week_bounds(day: date) -> tuple[date, date]:
    start = day - timedelta(days=day.weekday())
    return start, start + timedelta(days=6)


def _mean(values: list[float]) -> float | None:
    values = [v for v in values if v is not None]
    return round(statistics.fmean(values), 1) if values else None


def _pct(now: float | None, before: float | None) -> float | None:
    return round(100 * (now - before) / before, 1) if now is not None and before else None


def _clean(obj: Any) -> Any:
    """Drop empty values so the facts only contain what's known."""
    if isinstance(obj, dict):
        cleaned = {k: _clean(v) for k, v in obj.items()}
        return {k: v for k, v in cleaned.items() if v not in (None, {}, [])}
    return obj


def _training(activities: list[dict[str, Any]]) -> dict[str, Any]:
    by_sport: dict[str, dict[str, float]] = {}
    for a in activities:
        s = by_sport.setdefault(a["sport"], {"sessions": 0, "minutes": 0.0, "km": 0.0})
        s["sessions"] += 1
        s["minutes"] += (a.get("duration_seconds") or 0) / 60
        s["km"] += (a.get("distance_meters") or 0) / 1000
    return {
        "sessions": len(activities),
        "minutes": round(sum(s["minutes"] for s in by_sport.values())),
        "km": round(sum(s["km"] for s in by_sport.values()), 1),
        "load": round(sum(a.get("training_load") or 0 for a in activities)),
        "by_sport": {k: {"sessions": int(v["sessions"]), "minutes": round(v["minutes"]), "km": round(v["km"], 1) or None}
                     for k, v in sorted(by_sport.items(), key=lambda kv: -kv[1]["minutes"])},
    }


def facts(source: DataSource, week_start: date) -> dict[str, Any]:
    start, end = week_start, week_start + timedelta(days=6)
    lo, hi = start.isoformat(), end.isoformat()
    prev_lo = (start - timedelta(days=28)).isoformat()
    base_lo = (start - timedelta(days=BASELINE_DAYS)).isoformat()
    before = (start - timedelta(days=1)).isoformat()

    week_acts = source.activities(lo, hi)
    prev_acts = source.activities(prev_lo, before)
    training = _training(week_acts)
    prev = _training(prev_acts)
    training["vs_4_week_average"] = {
        "sessions_avg": round(prev["sessions"] / 4, 1), "minutes_avg": round(prev["minutes"] / 4), "load_avg": round(prev["load"] / 4),
        "minutes_pct_change": _pct(training["minutes"], prev["minutes"] / 4),
        "load_pct_change": _pct(training["load"], prev["load"] / 4),
    }
    training["prs"] = [a["name"] for a in week_acts if a.get("is_pr")]

    daily = source.daily(lo, hi)
    baseline = source.daily(base_lo, before)
    hrv, hrv_base = _mean([d.get("hrv_ms") for d in daily]), _mean([d.get("hrv_ms") for d in baseline])
    rhr, rhr_base = _mean([d.get("resting_hr") for d in daily]), _mean([d.get("resting_hr") for d in baseline])
    readiness = recovery_view(source.daily(base_lo, hi), days=7, today=end)["readiness"]["series"]
    recovery = {
        "sleep_score_avg": _mean([d.get("sleep_score") for d in daily]),
        "sleep_hours_avg": _mean([(d.get("sleep_seconds") or 0) / 3600 or None for d in daily]),
        "baseline_days": BASELINE_DAYS,
        "hrv_avg_ms": hrv, "hrv_baseline_ms": hrv_base, "hrv_vs_baseline_ms": round(hrv - hrv_base, 1) if hrv and hrv_base else None,
        "resting_hr_avg": rhr, "resting_hr_baseline": rhr_base,
        "resting_hr_vs_baseline": round(rhr - rhr_base, 1) if rhr and rhr_base else None,
        "readiness_avg": _mean([r["score"] for r in readiness if lo <= r["date"] <= hi and r.get("score") is not None]),
        "stress_avg": _mean([d.get("stress") for d in daily]),
    }

    steps = source.step_days(lo, hi)
    step_facts = {
        "avg_per_day": round(statistics.fmean(s["steps"] for s in steps)) if steps else None,
        "goal_days_hit": sum(1 for s in steps if s.get("step_goal") and s["steps"] >= s["step_goal"]) if steps else None,
        "days_recorded": len(steps) or None,
    }

    entries = source.entries(lo, hi)
    tags = Counter(t for e in entries for t in e.get("tags") or [])
    journal = {"entries": len(entries) or None, "mood_avg": _mean([e.get("mood") for e in entries]),
               "energy_avg": _mean([e.get("energy") for e in entries]), "top_tags": [t for t, _ in tags.most_common(3)]}

    out: dict[str, Any] = {"week_start": lo, "week_end": hi, "training": training, "recovery": recovery, "steps": step_facts,
                           "journal": journal}

    weather_rows = source.weather(lo, hi)
    if weather_rows:
        from . import weather

        hourly = weather.index_hourly(weather_rows)
        runs = [(a, c) for a in week_acts if a["sport"] == "Run" and (c := weather.activity_conditions(a, hourly))]
        if runs:
            hottest = max(runs, key=lambda ac: (ac[1]["temp_c"] or 0) + (ac[1]["dew_point_c"] or 0))
            out["weather"] = {"run_dew_point_avg_c": _mean([c["dew_point_c"] for _, c in runs]),
                              "hottest_run": {"name": hottest[0]["name"], "date": hottest[0]["start_date"], **hottest[1],
                                              "heat_penalty_pct": weather.heat_penalty_pct(hottest[1]["temp_c"], hottest[1]["dew_point_c"])}}

    try:
        nxt = journey_view(source.step_days(), source.daily(), source.preferences(), today=end, home=source.home()).get("next_milestone")
        if nxt:
            out["next_milestone"] = {"name": nxt.get("name"), "remaining_steps": nxt.get("remaining_steps"), "eta": nxt.get("eta")}
    except Exception:  # the journey needs a start date; the report doesn't
        logger.info("weekly report: no journey milestone")
    return _clean(out)


def _fmt_change(pct: float | None) -> str:
    return "" if pct is None else f" ({'+' if pct >= 0 else ''}{pct}% vs your 4-week average)"


def render_template(f: dict[str, Any]) -> str:
    """A fixed-wording report from the facts. Always available and always grounded."""
    t, r, s, j = f.get("training", {}), f.get("recovery", {}), f.get("steps", {}), f.get("journal", {})
    vs = t.get("vs_4_week_average", {})
    good, watch, nxt = [], [], []
    if t.get("sessions"):
        good.append(f"You trained {t['sessions']} times for {t['minutes']} minutes{_fmt_change(vs.get('minutes_pct_change'))}.")
    for pr in t.get("prs", []):
        good.append(f"New personal record: {pr}.")
    if s.get("goal_days_hit", 0) >= 5:
        good.append(f"You hit your step goal on {s['goal_days_hit']} days, averaging {s['avg_per_day']} steps.")
    if r.get("sleep_score_avg"):
        line = f"Sleep score averaged {r['sleep_score_avg']} over {r.get('sleep_hours_avg', '?')} hours a night."
        (good if r["sleep_score_avg"] >= 75 else watch).append(line)
    if (vs.get("load_pct_change") or 0) > 10:
        watch.append(f"Training load was {t['load']}, up {vs['load_pct_change']}% on your 4-week average.")
    if (r.get("hrv_vs_baseline_ms") or 0) < 0:
        watch.append(f"HRV averaged {r['hrv_avg_ms']} ms, {abs(r['hrv_vs_baseline_ms'])} ms below your 60-day normal of {r['hrv_baseline_ms']} ms.")
    elif r.get("hrv_avg_ms"):
        good.append(f"HRV averaged {r['hrv_avg_ms']} ms, at or above your 60-day normal of {r['hrv_baseline_ms']} ms.")
    if (r.get("resting_hr_vs_baseline") or 0) >= 3:
        watch.append(f"Resting heart rate averaged {r['resting_hr_avg']} bpm, {r['resting_hr_vs_baseline']} above normal.")
    if j.get("mood_avg"):
        tags = f" Most-used tags: {', '.join(j['top_tags'])}." if j.get("top_tags") else ""
        good.append(f"Journal mood averaged {j['mood_avg']} out of 5.{tags}")
    if (h := f.get("weather", {}).get("hottest_run")) and (h.get("heat_penalty_pct") or 0) >= 1:
        watch.append(f"Your hottest run ({h['name']}) was at {h.get('temp_c')} °C with a dew point of {h.get('dew_point_c')} °C: "
                     f"expect about {h['heat_penalty_pct']}% slower pace for the same effort in conditions like that.")
    if watch:
        nxt.append("Keep the easy days easy and protect your sleep until HRV and resting heart rate settle.")
    else:
        nxt.append("Things look steady: a good week to keep the routine going.")
    if m := f.get("next_milestone"):
        nxt.append(f"{m['remaining_steps']:,} steps to go to {m['name']}.")
    sections = [("What went well", good or ["A quiet week: no workouts or wellness data to celebrate yet."]),
                ("Watch", watch or ["Nothing stands out."]), ("Next week", nxt)]
    return "\n\n".join(f"### {title}\n" + "\n".join(f"- {line}" for line in lines) for title, lines in sections)


def narrate(f: dict[str, Any], provider: Any) -> tuple[str, bool]:
    """(body, grounded). Falls back to the template when the model keeps citing numbers that aren't in the facts."""
    from ..llm import grounding
    from ..llm.base import prompt

    system = prompt("weekly_system.md")
    user = f"Facts for the week {f['week_start']} to {f['week_end']} (JSON):\n{json.dumps(f, indent=1)}"
    body = provider.complete(system, user).text
    check = grounding.check(body, [f])
    if body and check["verified"]:
        return body, True
    if body:
        retry = provider.complete(system, f"{user}\n\nYour previous draft used numbers that are not in the facts: "
                                          f"{', '.join(check['unsupported'])}. Rewrite it using only numbers from the facts.")
        if retry.text and grounding.check(retry.text, [f])["verified"]:
            return retry.text, True
    return render_template(f), False


def build(source: DataSource, week_start: date, provider: Any | None) -> dict[str, Any]:
    """Facts plus body. Uses the model when given one; any model failure falls back to the template."""
    f = facts(source, week_start)
    if provider is not None and not getattr(provider, "tiny", False):  # a compact model only plans lookups: the template writes
        try:
            body, grounded = narrate(f, provider)
            if grounded:
                return {"week_start": f["week_start"], "facts": f, "body_md": body, "generator": f"{provider.name}:{provider.model}", "grounded": True}
        except Exception as exc:  # ProviderUnavailable, network errors: the template still gives a report
            logger.warning("weekly report: model failed, using template", extra={"error_type": type(exc).__name__})
    return {"week_start": f["week_start"], "facts": f, "body_md": render_template(f), "generator": "template", "grounded": True}


def generate(week_start: date, *, use_model: bool = True) -> dict[str, Any]:
    """Build and store the report for one week from your own data."""
    from .. import repository
    from ..database import connection
    from ..llm.factory import get_provider
    from .datasource import LiveSource

    provider = None
    if use_model:
        try:
            provider = get_provider()
        except Exception as exc:
            logger.info("weekly report: no model", extra={"error_type": type(exc).__name__})
    report = build(LiveSource(), week_start, provider)
    with connection() as db:
        repository.upsert_weekly_report(db, report["week_start"], report["facts"], report["body_md"], report["generator"], report["grounded"])
        return repository.get_weekly_report(db, report["week_start"])


def generate_if_due(today: date) -> dict[str, Any] | None:
    """After a sync: write last week's report once, if that week has any data. Never raises."""
    from .. import repository
    from ..database import connection

    last_start, last_end = week_bounds(today - timedelta(days=7))
    try:
        with connection() as db:
            if repository.get_weekly_report(db, last_start.isoformat()):
                return None
            has_data = db.execute("SELECT 1 FROM daily_metrics WHERE metric_date BETWEEN ? AND ? UNION SELECT 1 FROM activities "
                                  "WHERE start_date BETWEEN ? AND ? LIMIT 1",
                                  (last_start.isoformat(), last_end.isoformat(), last_start.isoformat(), last_end.isoformat())).fetchone()
        if not has_data:
            return None
        return generate(last_start)
    except Exception:
        logger.exception("weekly report failed")
        return None
