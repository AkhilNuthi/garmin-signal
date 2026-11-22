"""Check that every number in a model's answer is backed by the data it was given.

Numbers are pulled from the answer text, then matched against every number in the tool results
(plus common unit conversions: seconds → minutes/hours, metres → km, speed → pace, fractions → %).
A number is supported when some data value rounds to it at the answer's precision, or lies within 1%.
Dates, years, list markers and a few unit-free constants are not checked.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_DAY_MONTH = re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?(?:\s*[–-]\s*\d{{1,2}}(?:st|nd|rd|th)?)?\s+{MONTHS}", re.IGNORECASE)
_MONTH_DAY = re.compile(rf"\b{MONTHS}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s*[–-]\s*\d{{1,2}}(?:st|nd|rd|th)?)?\b", re.IGNORECASE)
_LIST_MARKER = re.compile(r"^\s*\d{1,2}[.)]\s", re.MULTILINE)
_CLOCK = re.compile(r"(?<![\d.])(\d{1,2}):([0-5]\d)(?![\d:])")
_NUMBER = re.compile(r"(?<![\w.])[-−]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\d])|(?<![\w.])[-−]?\d+(?:\.\d+)?(?![\d])")
EXEMPT = {0.0, 1.0, 2.0, 100.0}  # "one of", "out of 100" and similar carry no claim


def _decimals(token: str) -> int:
    return len(token.split(".")[1]) if "." in token else 0


def numbers_in_text(text: str) -> list[tuple[str, float, int]]:
    """(token, value, decimals) for each checkable number. Clock-style ``m:ss`` becomes seconds."""
    text = _LIST_MARKER.sub(" ", text)
    for pattern in (_ISO_DATE, _DAY_MONTH, _MONTH_DAY):
        text = pattern.sub(" ", text)
    found: list[tuple[str, float, int]] = []
    for m in _CLOCK.finditer(text):
        found.append((m.group(0), int(m.group(1)) * 60 + int(m.group(2)), 0))
    text = _CLOCK.sub(" ", text)
    for m in _NUMBER.finditer(text):
        token = m.group(0)
        value = abs(float(token.replace(",", "").replace("−", "-")))
        if token.isdigit() and len(token) == 4 and 1990 <= value <= 2100:
            continue  # a year
        if value in EXEMPT:
            continue
        found.append((token, value, _decimals(token)))
    return found


def _expand(key: str, value: float) -> Iterable[float]:
    yield abs(value)
    k = key.lower()
    if k.endswith(("_seconds", "_s", "seconds")) or k in ("sleep", "duration"):
        yield abs(value) / 60
        yield abs(value) / 3600
    if "meter" in k or "metre" in k or k.endswith("_m"):
        yield abs(value) / 1000
    if "speed" in k and value:
        yield 1000 / abs(value)            # pace, seconds per km
        yield abs(value) * 3.6             # km/h
    if "minutes" in k or k.endswith("_min"):
        yield abs(value) / 60
    if 0 < abs(value) <= 1:
        yield abs(value) * 100             # fraction shown as a percentage


def numbers_in_data(obj: Any, key: str = "") -> tuple[set[float], set[str]]:
    """Every number in ``obj`` (with unit conversions) and every m:ss / hh:mm string, as seconds-compatible tokens."""
    numbers: set[float] = set()
    clocks: set[str] = set()

    def walk(value: Any, k: str) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, int | float):
            numbers.update(_expand(k, float(value)))
        elif isinstance(value, str):
            for m in _CLOCK.finditer(value):
                clocks.add(f"{int(m.group(1))}:{m.group(2)}")
            for m in _NUMBER.finditer(_ISO_DATE.sub(" ", value)):
                numbers.add(abs(float(m.group(0).replace(",", "").replace("−", "-"))))
        elif isinstance(value, dict):
            for kk, vv in value.items():
                walk(vv, str(kk))
        elif isinstance(value, list | tuple):
            for vv in value:
                walk(vv, k)

    walk(obj, key)
    return numbers, clocks


def _supported(value: float, decimals: int, numbers: set[float]) -> bool:
    return any(round(v, decimals) == value or (value and abs(v - value) <= 0.01 * abs(value)) for v in numbers)


def check(answer: str, evidence: Iterable[Any]) -> dict[str, Any]:
    """``{"checked": n, "unsupported": [tokens], "verified": bool}`` for the numbers in ``answer``."""
    numbers: set[float] = set()
    clocks: set[str] = set()
    for item in evidence:
        n, c = numbers_in_data(item)
        numbers |= n
        clocks |= c
    for c in clocks:  # an "06:15" in the data supports "6:15" in the answer, and its seconds
        minutes, seconds = c.split(":")
        numbers.add(int(minutes) * 60 + int(seconds))
    found = numbers_in_text(answer)
    unsupported = [token for token, value, decimals in found if not _supported(value, decimals, numbers)]
    return {"checked": len(found), "unsupported": unsupported, "verified": not unsupported}
