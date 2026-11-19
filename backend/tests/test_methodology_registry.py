"""Every registered method has a write-up, a grade and at least one reference."""
from pathlib import Path

import pytest

from app.services.methods import GRADES, METHODS, method

DOCS = Path(__file__).resolve().parents[2] / "docs" / "methodology"


@pytest.mark.parametrize("key", sorted(METHODS))
def test_method_is_documented_graded_and_cited(key):
    entry = method(key)
    assert entry["grade"] in GRADES and entry["refs"] and entry["summary"]
    doc = DOCS / METHODS[key]["doc"]
    assert doc.is_file(), f"missing {doc}"
    assert f"v{entry['version']}" in doc.read_text(encoding="utf-8"), "doc version out of sync with methods.py"
