"""Where does Ask Signal spend its time? Reads logs/ask_timings.jsonl (one line per question).

    python scripts/ask_timings.py                 # all questions in the default log
    python scripts/ask_timings.py --last 20       # only the most recent 20
    python scripts/ask_timings.py --file other.jsonl --slowest 10

Prints: totals split into model / tools / grounding / other; the model time split into Ollama's own
load / prompt-processing / generation; per-call speeds; how rounds and prompt size grow; the slowest
tools; and the slowest questions with their step-by-step timeline.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

DEFAULT = Path(__file__).resolve().parent.parent / "logs" / "ask_timings.jsonl"


def load(path: Path, last: int | None) -> list[dict]:
    if not path.exists():
        sys.exit(f"No timings yet: {path} doesn't exist. Ask a few questions first.")
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows[-last:] if last else rows


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))]


def secs(ms: float) -> str:
    return f"{ms / 1000:.1f} s"


def table(headers: list[str], rows: list[list]) -> None:
    widths = [max(len(str(h)), *(len(str(r[i])) for r in rows)) if rows else len(h) for i, h in enumerate(headers)]
    print("  " + "  ".join(str(h).ljust(w) for h, w in zip(headers, widths, strict=True)))
    for row in rows:
        print("  " + "  ".join(str(c).ljust(w) for c, w in zip(row, widths, strict=True)))


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", type=Path, default=DEFAULT)
    parser.add_argument("--last", type=int, help="Only the most recent N questions")
    parser.add_argument("--slowest", type=int, default=5, help="How many slow questions to break down")
    args = parser.parse_args()
    rows = load(args.file, args.last)
    if not rows:
        sys.exit("The log is empty.")
    summaries = [r["summary"] for r in rows]
    totals = [s["total_ms"] for s in summaries]
    models = sorted({f"{r['provider']}, {r['model']}" for r in rows})

    print(f"\n{len(rows)} questions, {', '.join(models)}, {rows[0]['timestamp']} to {rows[-1]['timestamp']}\n")
    print("Latency per question")
    table(["p50", "p90", "max", "mean"], [[secs(pct(totals, 50)), secs(pct(totals, 90)), secs(max(totals)), secs(statistics.fmean(totals))]])

    print("\nWhere the time goes (share of all time)")
    grand = sum(totals) or 1
    parts = [("model", "model_ms"), ("tools", "tool_ms"), ("grounding", "grounding_ms"), ("other (HTTP, JSON, setup)", "other_ms")]
    table(["part", "total", "share", "per question"],
          [[name, secs(sum(s.get(k, 0) for s in summaries)), f"{100 * sum(s.get(k, 0) for s in summaries) / grand:.1f}%",
            secs(statistics.fmean(s.get(k, 0) for s in summaries))] for name, k in parts])

    model_total = sum(s["model_ms"] for s in summaries) or 1
    if any("prompt_ms" in s for s in summaries):
        print("\nInside the model time (Ollama's own numbers)")
        split = [("loading the model into memory", "load_ms"), ("reading the prompt", "prompt_ms"), ("writing tokens", "generate_ms")]
        table(["phase", "total", "share of model time"],
              [[name, secs(sum(s.get(k, 0) for s in summaries)), f"{100 * sum(s.get(k, 0) for s in summaries) / model_total:.1f}%"]
               for name, k in split])

    calls = [step for r in rows for step in r["timeline"] if step["step"] == "model"]
    print("\nModel calls")
    in_tok = [c.get("input_tokens", 0) for c in calls]
    gen = [c["output_tokens"] / (c["generate_ms"] / 1000) for c in calls if c.get("generate_ms") and c.get("output_tokens")]
    read = [c["input_tokens"] / (c["prompt_ms"] / 1000) for c in calls if c.get("prompt_ms") and c.get("input_tokens")]
    loads = [c["load_ms"] for c in calls if c.get("load_ms", 0) > 500]
    table(["calls", "per question", "prompt tokens p50", "max", "read tok/s", "write tok/s", "cold loads (>0.5 s)"],
          [[len(calls), f"{len(calls) / len(rows):.1f}", int(pct(in_tok, 50)), max(in_tok, default=0),
            int(statistics.fmean(read)) if read else "-", int(statistics.fmean(gen)) if gen else "-",
            f"{len(loads)} ({secs(sum(loads))})"]])

    by_call: dict[int, list[float]] = defaultdict(list)
    for r in rows:
        for i, step in enumerate(s for s in r["timeline"] if s["step"] == "model"):
            by_call[i + 1].append(step["ms"])
    print("\nModel call time by position in the conversation")
    table(["call #", "n", "p50", "mean prompt tokens"],
          [[i, len(v), secs(pct(v, 50)),
            int(statistics.fmean(s.get("input_tokens", 0) for r in rows for j, s in enumerate(x for x in r["timeline"] if x["step"] == "model")
                                 if j + 1 == i))] for i, v in sorted(by_call.items())])

    tools: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        for step in r["timeline"]:
            if step["step"] == "tool":
                tools[step["tool"]].append(step)
    if tools:
        print("\nTools (slowest first)")
        table(["tool", "calls", "p50", "max", "result size p50 (chars)", "failed"],
              [[name, len(v), f"{pct([s['ms'] for s in v], 50):.0f} ms", f"{max(s['ms'] for s in v):.0f} ms",
                int(pct([s.get("result_chars", 0) for s in v], 50)), sum(1 for s in v if not s.get("ok", True))]
               for name, v in sorted(tools.items(), key=lambda kv: -pct([s["ms"] for s in kv[1]], 50))])

    print(f"\nSlowest {args.slowest} questions")
    for r in sorted(rows, key=lambda r: -r["summary"]["total_ms"])[: args.slowest]:
        s = r["summary"]
        print(f"\n  {secs(s['total_ms'])}, {r['rounds']} rounds, {'repaired, ' if r.get('repaired') else ''}"
              f"{'verified' if r.get('verified') else 'UNVERIFIED'}, {r.get('question', '')[:80]}")
        for step in r["timeline"]:
            if step["step"] == "model":
                extra = ", ".join(f"{k[:-3]} {secs(step[k])}" for k in ("load_ms", "prompt_ms", "generate_ms") if k in step)
                print(f"    model  {secs(step['ms']):>7}  {step.get('input_tokens', 0):>5} in / {step.get('output_tokens', 0):>4} out"
                      f"  {step.get('tool_calls', 0)} tool calls  {extra}")
            elif step["step"] == "tool":
                print(f"    tool   {step['ms']:>5.0f} ms  {step['tool']} ({step.get('result_chars', 0)} chars)")
            else:
                print(f"    {step['step']:<6} {step['ms']:>5.0f} ms")
    print()


if __name__ == "__main__":
    main()
