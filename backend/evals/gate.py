"""Fail CI when Ask Signal's eval accuracy drops.

    python -m evals.gate results/ci.json --min-correct 80
    python -m evals.gate results/ci.json --min-correct 80 --baseline results/ollama-qwen3_8b-20261126.json --max-drop 5

Exits 1 when Correct is below ``--min-correct``, Grounded is below ``--min-grounded``, or, with ``--baseline``,
Correct is more than ``--max-drop`` points below the baseline **on the items both runs share** (so a 30-item
sample is compared with the same 30 items of a full baseline run, not its overall score). Exits 2 on a run that
errored on more than ``--max-errors`` items. Prints one line per check.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _first_attempts(results: dict) -> dict[str, bool]:
    return {r["id"]: r["scores"]["correct"] for r in results.get("items", [])
            if "scores" in r and r.get("attempt", 0) == 0 and r["scores"].get("correct") is not None}


def _pct(values) -> float | None:
    values = list(values)
    return round(100 * sum(values) / len(values), 1) if values else None


def check(results: dict, min_correct: float, min_grounded: float = 0.0, baseline: dict | None = None,
          max_drop: float = 5.0, max_errors: int = 0) -> tuple[int, list[str]]:
    """(exit code, report lines). 0 passes, 1 is a quality regression, 2 a broken run."""
    summary = results["summary"]
    lines = [f"{summary.get('provider')} {summary.get('model')}, prompt {summary.get('prompt_version', 'unknown')}, "
             f"n={summary.get('n')}"]
    code = 0
    if summary.get("errors", 0) > max_errors:
        lines.append(f"FAIL errors: {summary['errors']} items errored (max {max_errors})")
        code = 2
    ok = summary["correct_pct"] >= min_correct
    lines.append(f"{'ok  ' if ok else 'FAIL'} correct {summary['correct_pct']}% (min {min_correct}%)")
    code = code or (0 if ok else 1)
    ok = summary.get("grounded_pct", 0.0) >= min_grounded
    lines.append(f"{'ok  ' if ok else 'FAIL'} grounded {summary.get('grounded_pct')}% (min {min_grounded}%)")
    code = code or (0 if ok else 1)
    if baseline is not None:
        now, before = _first_attempts(results), _first_attempts(baseline)
        shared = sorted(set(now) & set(before))
        if not shared:
            lines.append("skip baseline: no items in common")
        else:
            now_pct, before_pct = _pct(now[i] for i in shared), _pct(before[i] for i in shared)
            drop = round(before_pct - now_pct, 1)
            ok = drop <= max_drop
            b = baseline.get("summary", {})
            lines.append(f"{'ok  ' if ok else 'FAIL'} vs baseline ({b.get('model')}, prompt {b.get('prompt_version', 'unknown')}) on "
                         f"{len(shared)} shared items: {now_pct}% vs {before_pct}% ({-drop:+.1f} points, max drop {max_drop})")
            regressed = [i for i in shared if before[i] and not now[i]]
            if regressed:
                lines.append(f"     regressed: {', '.join(regressed)}")
            code = code or (0 if ok else 1)
    return code, lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", type=Path, help="results JSON written by evals.run")
    parser.add_argument("--min-correct", type=float, required=True, help="lowest acceptable Correct, in percent")
    parser.add_argument("--min-grounded", type=float, default=0.0, help="lowest acceptable Grounded, in percent")
    parser.add_argument("--baseline", type=Path, help="earlier results JSON; compared on shared items")
    parser.add_argument("--max-drop", type=float, default=5.0, help="largest allowed drop below the baseline, in points")
    parser.add_argument("--max-errors", type=int, default=0, help="items allowed to error (e.g. a timeout)")
    args = parser.parse_args(argv)
    results = json.loads(args.results.read_text(encoding="utf-8"))
    baseline = json.loads(args.baseline.read_text(encoding="utf-8")) if args.baseline else None
    code, lines = check(results, args.min_correct, args.min_grounded, baseline, args.max_drop, args.max_errors)
    print("\n".join(lines))
    print("Eval gate passed." if code == 0 else "Eval gate FAILED.", file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
