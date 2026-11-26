"""Generate evals/generated.jsonl: template questions crossed over metrics, windows, stats and phrasings.

    python -m evals.generate           # rewrite generated.jsonl
    python -m evals.generate --check   # exit 1 if the committed file is stale

The output is deterministic (fixed seed, demo data, frozen TODAY). Items whose reference has no data are
skipped. About 30% of items land in the ``heldout`` split by hashing their id: report on them, never tune on them.
A ``forbid`` spec (the same metric over the window people confuse it with) is added when its value is clearly
different, so "right number, wrong window" counts as wrong.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

from . import reference

HERE = Path(__file__).resolve().parent
OUT = HERE / "generated.jsonl"
SEED = 20261117
TARGET = 200

# metric -> (spoken name, stats that make sense)
METRICS = {
    "resting_hr": ("resting heart rate", ["mean", "min", "max"]),
    "hrv_ms": ("HRV", ["mean", "min", "max"]),
    "sleep_score": ("sleep score", ["mean", "min", "max"]),
    "sleep_hours": ("hours of sleep per night", ["mean"]),
    "deep_sleep_hours": ("hours of deep sleep per night", ["mean"]),
    "rem_sleep_hours": ("hours of REM sleep per night", ["mean"]),
    "body_battery": ("daily Body Battery high", ["mean", "min", "max"]),
    "stress": ("daily stress level", ["mean", "max"]),
    "spo2": ("blood oxygen (SpO2)", ["mean", "min"]),
    "respiration": ("breathing rate", ["mean"]),
    "steps": ("daily steps", ["mean", "max", "total"]),
    "floors": ("floors climbed", ["mean", "total"]),
    "intensity_minutes": ("intensity minutes", ["total", "mean"]),
    "calories_burned": ("calories burned per day", ["mean"]),
    "active_calories_burned": ("active calories burned", ["total", "mean"]),
    "training_load": ("training load", ["total"]),
    "run_km": ("running distance in km", ["total"]),
    "active_minutes": ("minutes of exercise", ["total"]),
    "vo2max": ("VO2 max", ["mean"]),
}
# window token -> (phrase, the window people confuse it with)
WINDOWS = {
    "last_week": ("last week", "this_week"),
    "last7": ("over the last 7 days", "last14"),
    "last14": ("over the last 14 days", "last30"),
    "last30": ("over the last 30 days", "last14"),
    "last90": ("over the last 90 days", "last30"),
    "this_month": ("this month", "last_month"),
    "last_month": ("last month", "this_month"),
    "2026-09": ("in September", "2026-10"),
    "2026-08": ("in August", "2026-09"),
    "2026-07": ("in July", "2026-08"),
}
STAT_PHRASES = {
    "mean": ["What was my average {name} {window}?", "On average, what was my {name} {window}?", "avg {name} {window}?",
             "Can you tell me my mean {name} {window}?"],
    "min": ["What was my lowest {name} {window}?", "What's the minimum {name} I had {window}?"],
    "max": ["What was my highest {name} {window}?", "What was my peak {name} {window}?"],
    "total": ["What was my total {name} {window}?", "Add up my {name} {window}: what's the total?"],
}
DAYS = {
    "yesterday": "yesterday", "today": "last night", "-2d": "on Sunday", "-4d": "last Friday", "-6d": "last Wednesday",
    "2026-11-03": "on November 3rd", "2026-10-20": "on 20 October", "2026-09-15": "on September 15", "2026-08-01": "on 1 August",
}
DAY_METRICS = {"resting_hr": "resting heart rate", "hrv_ms": "HRV", "sleep_score": "sleep score", "steps": "step count",
               "stress": "average stress", "body_battery": "Body Battery high", "floors": "floors climbed",
               "spo2": "average SpO2"}
OVERNIGHT = {"hrv_ms", "sleep_score"}  # "last night" only reads naturally for these
DAY_PHRASES = ["What was my {name} {day}?", "{name} {day}?", "Tell me my {name} {day}."]
COMPARE_PAIRS = [("prev_week", "last_week", "last week compared with the week before"),
                 ("2026-09", "2026-10", "in October compared with September"),
                 ("prev7", "last7", "over the last 7 days compared with the 7 days before")]
COMPARE_METRICS = ["resting_hr", "hrv_ms", "sleep_score", "sleep_hours", "steps", "stress", "body_battery"]
COUNT_SPORTS = {"Run": "runs", "Walk": "walks", "Football": "football sessions", "Badminton": "badminton sessions", None: "workouts"}
COUNT_WINDOWS = {"last_week": "last week", "last14": "in the last 14 days", "last_month": "last month", "2026-09": "in September"}

AGG_TOOLS = ["@agg"]
DAY_TOOLS = ["@day"]
ACT_TOOLS = ["@act"]
ACTIVITY_METRICS = {"training_load", "run_km", "active_minutes"}


def split_of(item_id: str) -> str:
    return "heldout" if int(hashlib.sha256(item_id.encode()).hexdigest(), 16) % 10 < 3 else "dev"


def _distinct(expected: list[float], forbidden: list[float]) -> bool:
    return bool(forbidden) and all(abs(f - e) > 2 * max(0.15, 0.01 * abs(e)) for f in forbidden for e in expected)


def candidates(rng: random.Random) -> list[dict]:
    items: list[dict] = []
    for metric, (name, stats) in METRICS.items():
        for window, (wphrase, confused) in WINDOWS.items():
            for stat in stats:
                ref = {"fn": "stat", "args": {"metric": metric, "window": window, "stat": stat}}
                if stat == "mean" and metric in ACTIVITY_METRICS:
                    continue
                spoken = name.replace("daily ", "").replace(" per day", "") if stat == "total" else name  # not "total daily steps"
                question = rng.choice(STAT_PHRASES[stat]).format(name=spoken, window=wphrase)
                item = {"id": f"g-{metric}-{stat}-{window}", "category": "aggregate", "tags": ["generated", f"stat:{stat}"],
                        "question": question[0].upper() + question[1:],
                        "expected_tools": ACT_TOOLS + AGG_TOOLS if metric in ACTIVITY_METRICS else AGG_TOOLS, "reference": ref}
                forbid = {"fn": "stat", "args": {"metric": metric, "window": confused, "stat": stat}}
                expected = reference.resolve(ref)
                if not expected:
                    continue
                if _distinct(expected, reference.resolve(forbid)):
                    item["forbid"] = forbid
                items.append(item)
    for metric, name in DAY_METRICS.items():
        for when, phrase in DAYS.items():
            if when == "today" and metric not in OVERNIGHT:
                continue
            ref = {"fn": "day", "args": {"metric": metric, "when": when}}
            if not reference.resolve(ref):
                continue
            question = rng.choice(DAY_PHRASES).format(name=name, day=phrase)
            items.append({"id": f"g-day-{metric}-{when}", "category": "lookup", "tags": ["generated", "day"],
                          "question": question[0].upper() + question[1:], "expected_tools": DAY_TOOLS, "reference": ref})
    for metric in COMPARE_METRICS:
        for a, b, phrase in COMPARE_PAIRS:
            name = METRICS[metric][0]
            items.append({"id": f"g-cmp-{metric}-{b}", "category": "compare", "tags": ["generated", "compare"],
                          "question": f"How did my average {name} {phrase}?", "expected_tools": ["compare_periods", "summarize_metric", "metric_by_period"],
                          "reference": {"fn": "compare", "args": {"metric": metric, "a": a, "b": b}}})
    for sport, noun in COUNT_SPORTS.items():
        for window, phrase in COUNT_WINDOWS.items():
            ref = {"fn": "count", "args": {"window": window, "sport": sport}}
            if (reference.resolve(ref) or [0])[0] < 3:  # 0, 1 and 2 aren't checkable numbers in an answer
                continue
            items.append({"id": f"g-count-{(sport or 'all').lower()}-{window}", "category": "aggregate", "tags": ["generated", "count"],
                          "question": f"How many {noun} did I do {phrase}?", "expected_tools": ACT_TOOLS, "reference": ref})
    return items


def build() -> list[dict]:
    rng = random.Random(SEED)
    pool = candidates(rng)
    # keep every compare/count/day item, then fill to TARGET with a seeded sample of the stat grid
    fixed = [i for i in pool if i["category"] != "aggregate" or "count" in i["tags"]]
    grid = [i for i in pool if i not in fixed]
    chosen = fixed + rng.sample(grid, max(0, min(len(grid), TARGET - len(fixed))))
    for item in chosen:
        item["split"] = split_of(item["id"])
    return sorted(chosen, key=lambda i: i["id"])


def render(items: list[dict]) -> str:
    return "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="fail if generated.jsonl is out of date")
    args = parser.parse_args(argv)
    text = render(build())
    if args.check:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != text:
            print("generated.jsonl is stale: run python -m evals.generate", file=sys.stderr)
            return 1
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {text.count(chr(10))} items to {OUT.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
