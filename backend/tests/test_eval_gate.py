from __future__ import annotations

import json

from evals import gate, versioning


def _results(correct: dict[str, bool], grounded=100.0, errors=0, model="m", prompt="p1"):
    pct = round(100 * sum(correct.values()) / len(correct), 1)
    return {"summary": {"provider": "x", "model": model, "prompt_version": prompt, "n": len(correct), "errors": errors,
                        "correct_pct": pct, "grounded_pct": grounded},
            "items": [{"id": i, "attempt": 0, "scores": {"correct": c}} for i, c in correct.items()]}


def test_gate_checks_absolute_thresholds():
    assert gate.check(_results({"a": True, "b": True, "c": True, "d": False}), min_correct=70)[0] == 0
    code, lines = gate.check(_results({"a": True, "b": False}), min_correct=70)
    assert code == 1 and any(line.startswith("FAIL correct 50.0%") for line in lines)
    assert gate.check(_results({"a": True}, grounded=90.0), min_correct=0, min_grounded=95)[0] == 1
    assert gate.check(_results({"a": True}, errors=2), min_correct=0)[0] == 2


def test_gate_compares_with_the_baseline_on_shared_items_only():
    baseline = _results({"a": True, "b": True, "c": True, "d": False, "e": False, "f": False})  # 50% overall
    sample = _results({"a": True, "b": True, "c": False})  # 66.7% now, but 100% on these three before
    code, lines = gate.check(sample, min_correct=60, baseline=baseline, max_drop=5)
    assert code == 1 and "regressed: c" in lines[-1]
    assert gate.check(sample, min_correct=60, baseline=baseline, max_drop=40)[0] == 0
    assert gate.check(_results({"z": True}), min_correct=0, baseline=baseline)[0] == 0  # nothing shared: skipped


def test_gate_cli_exit_code(tmp_path, capsys):
    path = tmp_path / "r.json"
    path.write_text(json.dumps(_results({"a": True, "b": False})), encoding="utf-8")
    assert gate.main([str(path), "--min-correct", "40"]) == 0
    assert gate.main([str(path), "--min-correct", "80"]) == 1
    assert "prompt p1" in capsys.readouterr().out


def test_run_info_records_a_stable_prompt_version():
    info = versioning.run_info("ollama", "qwen3:8b")
    assert info["provider"] == "ollama" and info["model"] == "qwen3:8b"
    assert info["prompt_version"] and info["prompt_version"] == versioning.prompt_version()
