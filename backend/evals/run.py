"""Run the Ask Signal evals against a model.

    python -m evals.run --provider ollama --model qwen3:8b
    python -m evals.run --provider anthropic --model claude-haiku-5-5 --limit 10   # needs ANTHROPIC_API_KEY

Every question is asked about the demo athlete with "today" frozen at evals.reference.TODAY.
Scores per item:
  tool_selection  one of the expected tools was called (unanswerable items: always counted)
  correct         a reference value appears in the answer (1% or 0.15 tolerance); unanswerable items must
                  say the data isn't available and quote no numbers
  grounded        every number in the answer is backed by tool output (Signal's own grounding check)
Writes evals/results/<provider>-<model>-<date>.json and prints a markdown summary.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

os.environ.setdefault("GARMIN_SIGNAL_DB", str(Path(tempfile.mkdtemp(prefix="signal-evals-")) / "evals.sqlite3"))
os.environ.setdefault("GARMIN_SIGNAL_LOG_FILE", str(Path(tempfile.gettempdir()) / "signal-evals.log"))

from app import clock, database  # noqa: E402
from app.llm import agent  # noqa: E402
from app.llm.anthropic_provider import AnthropicProvider  # noqa: E402
from app.llm.grounding import numbers_in_text  # noqa: E402
from app.llm.ollama_provider import OllamaProvider  # noqa: E402

from . import reference  # noqa: E402

HERE = Path(__file__).resolve().parent
NO_DATA = re.compile(r"\b(no data|not (?:available|tracked|recorded|something)|doesn'?t (?:have|track|record|include)|don'?t have|"
                     r"(?:does|do) not (?:have|track|record|include)|no access|not have access|isn'?t (?:available|tracked|recorded)|can'?t (?:see|find|answer|tell)|no (?:information|record|records)|not in)\b",
                     re.IGNORECASE)
# Approximate USD per million tokens: (input, output). Cache reads are billed at ~5% of input, writes at 125%.
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50)}


def load_items(limit: int | None) -> list[dict]:
    items = [json.loads(line) for line in (HERE / "golden.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    return items[:limit] if limit else items


def matches(answer: str, expected: list[float]) -> bool:
    found = [value for _, value, _ in numbers_in_text(answer)]
    return any(abs(f - abs(e)) <= max(0.15, 0.01 * abs(e)) for f in found for e in expected if e is not None)


def cost(model: str, usage: dict) -> float | None:
    if model not in PRICES:
        return None
    price_in, price_out = PRICES[model]
    total = (usage.get("input_tokens", 0) * price_in + usage.get("output_tokens", 0) * price_out
             + usage.get("cache_read_input_tokens", 0) * price_in * 0.05 + usage.get("cache_creation_input_tokens", 0) * price_in * 1.25)
    return round(total / 1_000_000, 5)


def score(item: dict, result: dict) -> dict:
    tools = {s["tool"] for s in result["sources"]}
    answer = result["answer"]
    if item["reference"] is None:
        correct = bool(NO_DATA.search(answer)) and not numbers_in_text(answer)
        tool_ok = True
    else:
        correct = matches(answer, getattr(reference, item["reference"])())
        tool_ok = bool(tools & set(item["expected_tools"]))
    return {"tool_selection": tool_ok, "correct": correct, "grounded": result["grounding"]["verified"]}


def make_provider(name: str, model: str):
    if name == "ollama":
        return OllamaProvider(model, os.getenv("OLLAMA_URL", "http://127.0.0.1:11434"))
    return AnthropicProvider(model, os.getenv("ANTHROPIC_API_KEY", ""))


def summarize(rows: list[dict], provider: str, model: str) -> dict:
    ok = [r for r in rows if "error" not in r]

    def pct(key: str) -> float:
        return round(100 * sum(r["scores"][key] for r in ok) / len(ok), 1) if ok else 0.0

    costs = [r["cost_usd"] for r in ok if r.get("cost_usd") is not None]
    return {
        "provider": provider, "model": model, "n": len(rows), "errors": len(rows) - len(ok),
        "tool_selection_pct": pct("tool_selection"), "correct_pct": pct("correct"), "grounded_pct": pct("grounded"),
        "latency_p50_ms": round(statistics.median(r["latency_ms"] for r in ok)) if ok else None,
        "mean_rounds": round(statistics.fmean(r["rounds"] for r in ok), 2) if ok else None,
        "usd_per_question": round(statistics.fmean(costs), 5) if costs else None,
        "by_category": {c: round(100 * statistics.fmean(r["scores"]["correct"] for r in ok if r["category"] == c), 1)
                        for c in sorted({r["category"] for r in ok})},
    }


def markdown(summary: dict) -> str:
    cost_cell = f"${summary['usd_per_question']:.4f}" if summary["usd_per_question"] is not None else "local"
    return ("| Provider | Model | n | Correct | Grounded | Tool choice | p50 latency | $/question |\n"
            "|---|---|---|---|---|---|---|---|\n"
            f"| {summary['provider']} | {summary['model']} | {summary['n']} | {summary['correct_pct']}% | {summary['grounded_pct']}% | "
            f"{summary['tool_selection_pct']}% | {summary['latency_p50_ms'] / 1000 if summary['latency_p50_ms'] else '-'} s | {cost_cell} |")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", choices=["ollama", "anthropic"], required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)

    database.init_db()
    clock.today = lambda: reference.TODAY  # every tool and the agent read today through this seam
    provider = make_provider(args.provider, args.model)
    rows = []
    for item in load_items(args.limit):
        try:
            result = agent.ask(item["question"], "demo", provider)
        except Exception as exc:  # record and continue: one failure shouldn't sink the run
            rows.append({"id": item["id"], "category": item["category"], "error": f"{type(exc).__name__}: {exc}"})
            print(f"  ✗ {item['id']}: {exc}", file=sys.stderr)
            continue
        scores = score(item, result)
        rows.append({"id": item["id"], "category": item["category"], "question": item["question"], "answer": result["answer"],
                     "tools": [s["tool"] for s in result["sources"]], "sources": result["sources"], "scores": scores, "grounding": result["grounding"],
                     "rounds": result["rounds"], "latency_ms": result["latency_ms"], "usage": result["usage"],
                     "cost_usd": cost(args.model, result["usage"])})
        print(f"  {'✓' if scores['correct'] else '✗'} {item['id']}", file=sys.stderr)

    summary = summarize(rows, args.provider, args.model)
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    out = args.out or HERE / "results" / f"{args.provider}-{args.model.replace(':', '_').replace('/', '_')}-{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "items": rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(markdown(summary))
    print(f"\nResults: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
