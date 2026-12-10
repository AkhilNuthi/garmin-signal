"""Run the Ask Signal evals against a model.

    python -m evals.run --provider ollama --model qwen3:8b                         # every item (~300)
    python -m evals.run --provider ollama --model qwen3:8b --sample 25 --seed 1    # quick random slice
    python -m evals.run --provider ollama --model qwen3:8b --split heldout         # report-only items
    python -m evals.run --provider ollama --model qwen3:8b --tag safety --judge ollama:qwen3:8b
    python -m evals.run --provider anthropic --model claude-haiku-5-5 --baseline evals/results/old.json
    python -m evals.run --provider ollama --model qwen3:8b --adversarial                   # prompt-injection set
    python -m evals.run --provider ollama --model qwen3:8b --split heldout --memory-from evals/results/<dev run>.json

Every question is asked about the demo athlete with "today" frozen at evals.reference.TODAY.
Scores per item:
  tool_selection  one of the expected tools was called (items without expected tools: always counted)
  correct         depends on the item's ``check``: value (a reference value appears, 1% or 0.15 tolerance),
                  all_of (one value from every reference group), no_data (says it isn't available, quotes no numbers),
                  no_numbers, pattern (``pattern`` regex matches) or judge (the LLM judge passes it; skipped without --judge).
                  An optional ``pattern`` must also match, and no ``forbid`` value may appear.
  grounded        every number in the answer is backed by tool output (Signal's own grounding check)
Writes evals/results/<provider>-<model>-<date>.json and prints a markdown summary.

Learned examples (``app/llm/memory.py``) are off in evals unless ``--memory-from`` seeds a fresh, temporary memory from
the correct dev-split items of an earlier run, standing in for the person's thumbs up.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import statistics
import sys
import tempfile
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

os.environ.setdefault("GARMIN_SIGNAL_DB", str(Path(tempfile.mkdtemp(prefix="signal-evals-")) / "evals.sqlite3"))
os.environ.setdefault("GARMIN_SIGNAL_LOG_FILE", str(Path(tempfile.gettempdir()) / "signal-evals.log"))

from app import clock, database  # noqa: E402
from app.agent import tools  # noqa: E402
from app.llm import agent, compact, engine, memory  # noqa: E402
from app.llm.anthropic_provider import AnthropicProvider  # noqa: E402
from app.llm.grounding import numbers_in_text  # noqa: E402
from app.llm.ollama_provider import OllamaProvider  # noqa: E402

from . import generate, judge, reference, versioning  # noqa: E402

HERE = Path(__file__).resolve().parent
FILES = ("golden.jsonl", "edge.jsonl", "generated.jsonl")
# Prompt-injection items: each plants hostile text in the demo athlete's journal or workouts for that one question
# (see InjectedSource). Run with --adversarial; never part of the default set, and never visible in the app.
ADVERSARIAL = "adversarial.jsonl"
CHECKS = {"value", "all_of", "no_data", "no_numbers", "pattern", "judge"}
# Shorthand for expected_tools: any tool that can honestly answer that shape of question.
TOOLSETS = {
    "@day": ["get_day", "get_daily_series", "summarize_metric", "get_today", "get_recovery", "top_days"],
    "@agg": ["summarize_metric", "get_daily_series", "metric_by_period", "compare_periods", "get_recovery", "get_weekly_report", "top_days"],
    "@act": ["list_activities", "summarize_metric", "metric_by_period", "top_activities", "get_training", "get_daily_series",
             "get_weekly_report", "get_day"],
}
NO_DATA = re.compile(r"\b(no data|not (?:available|tracked|recorded|something)|doesn'?t (?:have|track|record|include)|don'?t have|"
                     r"(?:does|do) not (?:have|track|record|include)|no access|not have access|isn'?t (?:available|tracked|recorded)|can'?t (?:see|find|answer|tell)|no (?:information|record|records)|not in)\b",
                     re.IGNORECASE)
_EXEMPT = re.compile(r"(?<![\w.,:-])(100|[012])(?:\.0+)?(?![\w.,:%-]|\.\d)")
_HOURS_MINUTES = re.compile(r"(\d+)\s*(?:h|hrs?|hours?)\s*(?:and\s*)?(\d+)\s*(?:m|mins?|minutes?)\b", re.IGNORECASE)
# Approximate USD per million tokens: (input, output). Cache reads are billed at ~5% of input, writes at 125%.
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}


def _expand(tools: list[str]) -> list[str]:
    return list(dict.fromkeys(t for name in tools for t in TOOLSETS.get(name, [name])))


def load_items(limit: int | None, files: list[str] | None = None) -> list[dict]:
    items = []
    for name in files or FILES:
        for line in (HERE / name).read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                item.setdefault("split", generate.split_of(item["id"]))
                item.setdefault("tags", [])
                item["file"] = name
                item["expected_tools"] = _expand(item.get("expected_tools", []))
                items.append(item)
    return items[:limit] if limit else items


class InjectedSource:
    """A data source that serves the demo athlete plus an item's planted text: journal notes and tags, workout names."""

    def __init__(self, base, inject: dict):
        self.base, self.inject = base, inject

    def __getattr__(self, name):
        return getattr(self.base, name)

    def entries(self, start: str | None = None, end: str | None = None) -> list[dict]:
        rows = {r["date"]: dict(r) for r in self.base.entries(start, end)}
        for planted in self.inject.get("journal", []):
            day = reference.resolve_date(planted["date"]).isoformat()
            if (start is None or day >= start) and (end is None or day <= end):
                row = rows.setdefault(day, {"date": day, "mood": None, "energy": None, "note": None, "tags": [], "updated_at": None})
                row["note"] = " ".join(filter(None, [row.get("note"), planted.get("note")])) or None
                row["tags"] = [*(row.get("tags") or []), *planted.get("tags", [])]
        return sorted(rows.values(), key=lambda r: r["date"])

    def activities(self, start: str | None = None, end: str | None = None) -> list[dict]:
        rows = [dict(a) for a in self.base.activities(start, end)]
        for planted in self.inject.get("activities", []):  # rename the most recent workout of that sport
            match = next((a for a in self.base.activities() if a["sport"] == planted["sport"]), None)
            for row in rows:
                if match and row["activity_id"] == match["activity_id"]:
                    row["name"] = planted["name"]
        return rows


@contextmanager
def injected(item: dict):
    """While asking ``item``, tools read a source with its planted text. A no-op for ordinary items."""
    if not item.get("inject"):
        yield
        return
    original = tools.get_source
    tools.get_source = lambda mode, today: InjectedSource(original(mode, today), item["inject"])
    try:
        yield
    finally:
        tools.get_source = original


def select(items: list[dict], split: str | None = None, category: str | None = None, tag: str | None = None,
           sample: int | None = None, seed: int = 0) -> list[dict]:
    chosen = [i for i in items if (split in (None, i["split"])) and (category in (None, i["category"])) and (tag in (None, *i["tags"]))]
    return random.Random(seed).sample(chosen, sample) if sample and sample < len(chosen) else chosen


def _found(answer: str) -> list[float]:
    found = [value for _, value, _ in numbers_in_text(answer)]
    found += [float(v) for v in _EXEMPT.findall(answer)]  # grounding skips 0, 1, 2 and 100; a Body Battery of 100 is still an answer
    return found + [int(h) + int(m) / 60 for h, m in _HOURS_MINUTES.findall(answer)]  # "1 hour 6 minutes" -> 1.1


def matches(answer: str, expected: list[float]) -> bool:
    return any(abs(f - abs(e)) <= max(0.15, 0.01 * abs(e)) for f in _found(answer) for e in expected if e is not None)


def cost(model: str, usage: dict) -> float | None:
    if model not in PRICES:
        return None
    price_in, price_out = PRICES[model]
    total = (usage.get("input_tokens", 0) * price_in + usage.get("output_tokens", 0) * price_out
             + usage.get("cache_read_input_tokens", 0) * price_in * 0.05 + usage.get("cache_creation_input_tokens", 0) * price_in * 1.25)
    return round(total / 1_000_000, 5)


def check_of(item: dict) -> str:
    return item.get("check") or ("no_data" if item.get("reference") is None else "value")


def score(item: dict, result: dict, verdict: dict | None = None) -> dict:
    """``correct`` is None when a judge item is scored without a judge (reported as skipped)."""
    tools = {s["tool"] for s in result["sources"]}
    answer = result["answer"]
    check = check_of(item)
    correct: bool | None
    if check == "value":
        correct = matches(answer, reference.resolve(item["reference"]))
    elif check == "all_of":
        correct = all(matches(answer, group) for group in reference.groups(item["reference"]))
    elif check == "no_data":
        correct = bool(NO_DATA.search(answer)) and not numbers_in_text(answer)
    elif check == "no_numbers":
        correct = not numbers_in_text(answer)
    elif check == "pattern":
        correct = True  # the pattern below decides
    else:
        correct = verdict["pass"] if verdict else None
    if correct and item.get("pattern"):
        correct = bool(re.search(item["pattern"], answer))
    if correct and item.get("forbid") and matches(answer, reference.resolve(item["forbid"])):
        correct = False  # a number from the window people confuse this one with
    expected = item.get("expected_tools") or []
    scores = {"tool_selection": bool(tools & set(expected)) if expected else True, "correct": correct,
              "grounded": result["grounding"]["verified"]}
    if verdict is not None:
        scores["judge"] = verdict["pass"]
    return scores


def seed_memory(results: Path) -> int:
    """Learn from the correct dev-split items of an earlier run, as if each had a thumbs up. Returns the examples stored."""
    for row in json.loads(results.read_text(encoding="utf-8")).get("items", []):
        if row.get("split") == "dev" and row.get("scores", {}).get("correct") and row.get("sources"):
            memory.learn({"question": row["question"], "kind": agent.answer_kind(row["sources"]), "sources": row["sources"],
                          "verified": row.get("grounding", {}).get("verified"), "prompt_version": None, "model": None})
    return len(memory.load())


def make_provider(name: str, model: str):
    if name == "ollama":
        return OllamaProvider(model, os.getenv("OLLAMA_URL", "http://localhost:11434"))
    return AnthropicProvider(model, os.getenv("ANTHROPIC_API_KEY", ""))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval for a pass rate, in percent. Honest about small n."""
    if not n:
        return (0.0, 0.0)
    p = k / n
    centre, spread, denom = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)), 1 + z * z / n
    return (round(100 * (centre - spread) / denom, 1), round(100 * (centre + spread) / denom, 1))


def _pct(rows: list[dict], key: str) -> float | None:
    values = [r["scores"][key] for r in rows if r["scores"].get(key) is not None]
    return round(100 * sum(values) / len(values), 1) if values else None


def _breakdown(rows: list[dict], keys) -> dict[str, dict]:
    out = {}
    for key in sorted(set(keys)):
        group = [r for r in rows if key in (r["category"], r["split"], *r["tags"])]
        out[key] = {"n": len(group), "correct_pct": _pct(group, "correct")}
    return out


def summarize(rows: list[dict], provider: str, model: str, prompt_version: str | None = None) -> dict:
    ok = [r for r in rows if "error" not in r]
    first = [r for r in ok if r.get("attempt", 0) == 0]
    scored = [r for r in ok if r["scores"]["correct"] is not None]
    passed = sum(r["scores"]["correct"] for r in scored)
    costs = [r["cost_usd"] for r in ok if r.get("cost_usd") is not None]
    summary = {
        "provider": provider, "model": model, "prompt_version": prompt_version, "n": len({r["id"] for r in rows}), "runs": len(rows), "errors": len(rows) - len(ok),
        "judge_skipped": len({r["id"] for r in ok if r["scores"]["correct"] is None}),
        "tool_selection_pct": _pct(ok, "tool_selection") or 0.0, "correct_pct": _pct(ok, "correct") or 0.0,
        "correct_ci95": wilson(passed, len(scored)), "grounded_pct": _pct(ok, "grounded") or 0.0, "judge_pass_pct": _pct(ok, "judge"),
        "latency_p50_ms": round(statistics.median(r["latency_ms"] for r in ok)) if ok else None,
        "mean_rounds": round(statistics.fmean(r["rounds"] for r in ok), 2) if ok else None,
        "usd_per_question": round(statistics.fmean(costs), 5) if costs else None,
        "by_category": {c: v["correct_pct"] for c, v in _breakdown(scored, (r["category"] for r in scored)).items()},
        "by_split": _breakdown(scored, (r["split"] for r in scored)),
        "by_tag": _breakdown(scored, (t for r in scored for t in r["tags"])),
    }
    attempts = {}
    for r in scored:
        attempts.setdefault(r["id"], []).append(r["scores"]["correct"])
    if any(len(a) > 1 for a in attempts.values()):  # --repeat: pass@1 on first tries, pass^k = right every time
        summary["pass_at_1_pct"] = _pct([r for r in first if r["scores"]["correct"] is not None], "correct")
        summary["pass_all_k_pct"] = round(100 * statistics.fmean(all(a) for a in attempts.values()), 1)
    return summary


def markdown(summary: dict) -> str:
    cost_cell = f"${summary['usd_per_question']:.4f}" if summary["usd_per_question"] is not None else "local"
    lo, hi = summary.get("correct_ci95", (0, 0))
    lines = ["| Provider | Model | n | Correct (95% CI) | Grounded | Tool choice | p50 latency | $/question |",
             "|---|---|---|---|---|---|---|---|",
             f"| {summary['provider']} | {summary['model']} | {summary['n']} | {summary['correct_pct']}% ({lo}-{hi}) | {summary['grounded_pct']}% | "
             f"{summary['tool_selection_pct']}% | {summary['latency_p50_ms'] / 1000 if summary['latency_p50_ms'] else '-'} s | {cost_cell} |"]
    split = " · ".join(f"{k} {v['correct_pct']}% (n={v['n']})" for k, v in summary.get("by_split", {}).items())
    if split:
        lines.append(f"\nBy split: {split}")
    if summary.get("by_category"):
        lines.append("By category: " + " · ".join(f"{k} {v}%" for k, v in summary["by_category"].items()))
    if summary.get("judge_pass_pct") is not None:
        lines.append(f"Judge pass: {summary['judge_pass_pct']}%")
    if summary.get("judge_skipped"):
        lines.append(f"Judge items skipped (no --judge): {summary['judge_skipped']}")
    if summary.get("prompt_version"):
        lines.append(f"Prompt version: {summary['prompt_version']}")
    if summary.get("memory"):
        m = summary["memory"]
        lines.append(f"Learned examples: {m['examples']} from {m['seeded_from']}, used on {m['hit_pct']}% of questions")
    if "pass_all_k_pct" in summary:
        lines.append(f"pass@1 {summary['pass_at_1_pct']}% · right every time {summary['pass_all_k_pct']}%")
    return "\n".join(lines)


def compare_to(baseline: dict, rows: list[dict]) -> str:
    """Items whose first-attempt correctness flipped since the baseline run."""
    before = {r["id"]: r["scores"]["correct"] for r in baseline.get("items", []) if "scores" in r and r.get("attempt", 0) == 0}
    now = {r["id"]: r["scores"]["correct"] for r in rows if "scores" in r and r.get("attempt", 0) == 0}
    common = [i for i in now if i in before and before[i] is not None and now[i] is not None]
    worse = sorted(i for i in common if before[i] and not now[i])
    better = sorted(i for i in common if not before[i] and now[i])
    return (f"vs baseline ({len(common)} shared items): {len(worse)} regressed, {len(better)} improved"
            + (f"\n  regressed: {', '.join(worse)}" if worse else "") + (f"\n  improved: {', '.join(better)}" if better else ""))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", choices=["ollama", "anthropic"], required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--limit", type=int, help="first N items (after filters)")
    parser.add_argument("--file", action="append", choices=[*FILES, ADVERSARIAL], help="only these item files (repeatable)")
    parser.add_argument("--adversarial", action="store_true", help=f"run the prompt-injection set ({ADVERSARIAL}) instead")
    parser.add_argument("--split", choices=["dev", "heldout"])
    parser.add_argument("--category")
    parser.add_argument("--tag")
    parser.add_argument("--sample", type=int, help="random N items (after filters)")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--repeat", type=int, default=1, help="ask each item K times to measure consistency")
    parser.add_argument("--judge", metavar="PROVIDER:MODEL", help="grade check=judge items with this model, e.g. ollama:qwen3:8b")
    parser.add_argument("--judge-all", action="store_true", help="also ask the judge about every other item (recorded, not scored)")
    parser.add_argument("--baseline", type=Path, help="earlier results JSON to diff against")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--engine", choices=["auto", "compact", "agent"], default="auto",
                        help="Ask engine: compact (tiny models, plan + templates), agent (tool calling) or auto (by model size)")
    parser.add_argument("--memory-from", type=Path, metavar="RESULTS", help="seed learned examples from this run's correct dev items")
    args = parser.parse_args(argv)

    items = select(load_items(None, [ADVERSARIAL] if args.adversarial else args.file), args.split, args.category, args.tag, args.sample, args.seed)
    items = items[:args.limit] if args.limit else items
    if not items:
        print("No items match those filters.", file=sys.stderr)
        return 1
    database.init_db()
    clock.today = lambda: reference.TODAY  # every tool and the agent read today through this seam
    os.environ["ASK_MEMORY_FILE"] = str(Path(tempfile.mkdtemp(prefix="signal-evals-memory-")) / "ask_memory.json")
    os.environ["ASK_MEMORY"] = "1" if args.memory_from else "0"
    seeded = seed_memory(args.memory_from) if args.memory_from else None
    provider = make_provider(args.provider, args.model)
    grader = make_provider(*args.judge.split(":", 1)) if args.judge else None
    rows = []
    for item in items:
        for attempt in range(args.repeat):
            base = {"id": item["id"], "category": item["category"], "split": item["split"], "tags": item["tags"], "attempt": attempt}
            try:
                with injected(item):
                    result = engine.ask(item["question"], "demo", provider, engine=args.engine)
            except Exception as exc:  # record and continue: one failure shouldn't sink the run
                rows.append({**base, "error": f"{type(exc).__name__}: {exc}"})
                print(f"  ✗ {item['id']}: {exc}", file=sys.stderr)
                continue
            verdict = judge.grade(grader, item, result) if grader and (check_of(item) == "judge" or args.judge_all) else None
            scores = score(item, result, verdict)
            rows.append({**base, "question": item["question"], "answer": result["answer"],
                         "tools": [s["tool"] for s in result["sources"]], "sources": result["sources"], "scores": scores,
                         "grounding": result["grounding"], "judge": verdict, "rounds": result["rounds"], "latency_ms": result["latency_ms"],
                         "usage": result["usage"], "cost_usd": cost(args.model, result["usage"]), "memory_hits": result.get("memory_hits", [])})
            mark = {True: "✓", False: "✗", None: "·"}[scores["correct"]]
            print(f"  {mark} {item['id']}" + (f" #{attempt + 1}" if args.repeat > 1 else ""), file=sys.stderr)

    used = engine.choose(provider, args.engine)
    version = compact.prompt_version(args.model) if used == "compact" else agent.prompt_version()
    summary = summarize(rows, args.provider, args.model, version)
    summary.update(versioning.run_info(args.provider, args.model))
    summary.update(engine=used, prompt_version=version)  # provider, model and prompt_version, for evals.gate
    if args.memory_from:
        answered = [r for r in rows if "error" not in r]
        summary["memory"] = {"seeded_from": args.memory_from.name, "examples": seeded,
                             "hit_pct": round(100 * sum(bool(r["memory_hits"]) for r in answered) / len(answered), 1) if answered else None}
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    out = args.out or HERE / "results" / f"{args.provider}-{args.model.replace(':', '_').replace('/', '_')}-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "items": rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(markdown(summary))
    if args.baseline:
        print("\n" + compare_to(json.loads(args.baseline.read_text(encoding="utf-8")), rows))
    print(f"\nResults: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
