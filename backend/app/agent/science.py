"""A small, vetted research library for Ask Signal (``science.json``) and a keyword search over it.

Each entry is one claim with its citation and the strength of its evidence. The agent may only
cite research that this search returned, so citations stay real and their numbers pass grounding.
Search is plain keyword scoring (no embeddings), so it works offline with a local model.
"""
from __future__ import annotations

import json
import math
import re
from functools import cache
from pathlib import Path
from typing import Any

LIBRARY = Path(__file__).with_name("science.json")
_STOP = {"a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "how", "i", "if", "in", "is", "it",
         "my", "of", "on", "or", "s", "t", "good", "bad", "should", "so", "the", "to", "what", "when", "why", "with", "you", "your", "me", "much", "many"}
_KEYWORD_WEIGHT = 3.0
_RELATIVE_FLOOR = 0.5  # leave out entries matching less than half as well as the best: they read as off-topic


def _tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words if w not in _STOP]


@cache
def library() -> list[dict[str, Any]]:
    return json.loads(LIBRARY.read_text(encoding="utf-8"))


@cache
def _index() -> tuple[list[tuple[set[str], set[str]]], dict[str, float]]:
    docs = [(set(_tokens(" ".join(e["keywords"]) + " " + e["topic"])), set(_tokens(e["claim"]))) for e in library()]
    df: dict[str, int] = {}
    for keys, body in docs:
        for token in keys | body:
            df[token] = df.get(token, 0) + 1
    n = len(docs)
    return docs, {t: math.log(1 + n / c) for t, c in df.items()}


def search(query: str, n: int = 3) -> list[dict[str, Any]]:
    """The ``n`` best-matching entries for ``query``, best first; entries matching nothing are left out."""
    docs, idf = _index()
    terms = set(_tokens(query))
    scored = []
    for entry, (keys, body) in zip(library(), docs, strict=True):
        score = sum(idf.get(t, 0) * (_KEYWORD_WEIGHT if t in keys else 1.0 if t in body else 0.0) for t in terms)
        if score > 0:
            scored.append((score, entry))
    scored.sort(key=lambda s: -s[0])
    return [entry for score, entry in scored[:n] if score >= scored[0][0] * _RELATIVE_FLOOR]


def topics() -> list[str]:
    return [e["topic"] for e in library()]
