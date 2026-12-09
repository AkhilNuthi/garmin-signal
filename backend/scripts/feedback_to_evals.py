"""Turn thumbs-down Ask answers into draft eval items for a person to review. Nothing is added to the eval set.

    python scripts/feedback_to_evals.py                            # logs/ask_feedback.jsonl -> logs/ask_feedback_review.jsonl
    python scripts/feedback_to_evals.py --file other.jsonl --out drafts.jsonl

For each answer only its latest rating counts (a thumbs-down changed to up is dropped). Questions already in the
eval set, and repeats, are skipped. Each draft is a ``check: judge`` item whose rubric quotes the person's comment;
the disliked answer, model and prompt_version sit under ``_feedback`` for context. To adopt a draft: give it a
reference (or a sharper rubric), delete ``_feedback`` and move it into evals/edge.jsonl. The review file can hold
personal questions, so it stays in logs/ (git-ignored) by default.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
DEFAULT = BACKEND / "logs" / "ask_feedback.jsonl"
EVALS = BACKEND / "evals"


def _key(question: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", question.lower()).strip()


def _known_questions() -> set[str]:
    known = set()
    for path in EVALS.glob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                known.add(_key(json.loads(line)["question"]))
    return known


def latest_ratings(path: Path) -> list[dict]:
    """The last rating per answer_id, in the order answers were first rated. Unreadable lines are skipped."""
    latest: dict[str, dict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(entry, dict) and entry.get("answer_id") and entry.get("question"):
            latest[entry["answer_id"]] = entry
    return list(latest.values())


def draft(entry: dict) -> dict:
    comment = entry.get("comment")
    rubric = ("TODO: write what a correct answer must contain. The person rated this answer down"
              + (f' and said: "{comment}".' if comment else " without a comment."))
    return {"id": f"fb-{entry['answer_id'][:8]}", "category": "feedback", "tags": ["feedback"], "question": entry["question"],
            "expected_tools": [], "check": "judge", "rubric": rubric,
            "_feedback": {k: entry.get(k) for k in ("timestamp", "answer", "comment", "kind", "model", "provider", "prompt_version")}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", type=Path, default=DEFAULT, help="feedback log to read")
    parser.add_argument("--out", type=Path, help="review file to write (default: ask_feedback_review.jsonl next to --file)")
    args = parser.parse_args(argv)
    if not args.file.exists():
        print(f"No feedback yet: {args.file} doesn't exist.", file=sys.stderr)
        return 1
    seen = _known_questions()
    drafts = []
    for entry in latest_ratings(args.file):
        key = _key(entry["question"])
        if entry.get("rating") == "down" and key not in seen:
            seen.add(key)
            drafts.append(draft(entry))
    out = args.out or args.file.with_name("ask_feedback_review.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in drafts), encoding="utf-8")
    print(f"{len(drafts)} draft item(s) for review in {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
