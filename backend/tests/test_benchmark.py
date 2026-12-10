from __future__ import annotations

import json

from evals import benchmark


def test_speed_comes_from_the_agent_timing_log(tmp_path):
    log = tmp_path / "t.jsonl"
    rows = [{"summary": {"output_tokens": 100, "generate_ms": 4000, "input_tokens": 6000, "prompt_ms": 2000}},
            {"summary": {"output_tokens": 50, "generate_ms": 1000, "input_tokens": 6000, "prompt_ms": 1000}}]
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\nbroken\n", encoding="utf-8")
    assert benchmark.speed(log) == {"tokens_per_s": 30.0, "prompt_tokens_per_s": 4000, "mean_output_tokens": 75}
    assert benchmark.speed(tmp_path / "missing.jsonl")["tokens_per_s"] is None


def test_markdown_table_has_a_row_per_model_and_marks_skipped_ones():
    report = {"date": "2026-12-09", "eval_args": ["--split", "dev", "--limit", "3"],
              "host": {"platform": "Windows 11", "ollama_version": "0.40.21",
                       "nvidia": {"gpu": "RTX 4060", "memory_total_mib": 8188, "memory_used_mib": 6000, "driver": "610"}},
              "models": [{"model": "qwen3:8b", "parameter_size": "8.2B", "quantization": "Q4_K_M", "disk_bytes": 5.2e9,
                          "options": {"num_ctx": 12288}, "summary": {"n": 3, "correct_pct": 100.0, "correct_ci95": [43.8, 100.0],
                                                                     "grounded_pct": 100.0, "tool_selection_pct": 100.0},
                          "latency_p50_ms": 1600, "latency_p95_ms": 2200, "tokens_per_s": 41.0, "gpu_percent": 100,
                          "loaded_bytes": 6.0e9, "context_length": 12288},
                         {"model": "qwen3:14b", "error": "not downloaded"}]}
    table = benchmark.markdown(report)
    assert "RTX 4060 (8 GB VRAM" in table and "`--split dev --limit 3`" in table
    assert "| qwen3:8b | 8.2B · Q4_K_M | 5.2 GB | 3 | 100.0% (43.8–100.0) |" in table and "| 41.0 | 100% | 6.0 GB | 12288 |" in table
    assert "| qwen3:14b |" in table and "skipped: not downloaded" in table


def test_percentile_is_nearest_rank():
    assert benchmark.percentile([5, 1, 3, 2, 4], 50) == 3 and benchmark.percentile([], 95) is None


def test_the_memory_budget_uses_the_loaded_size():
    assert benchmark.within_budget({"loaded_bytes": 480e6}, 500) is True
    assert benchmark.within_budget({"loaded_bytes": 5.2e9}, 500) is False
    assert benchmark.within_budget({}, 500) is None and benchmark.within_budget({"loaded_bytes": 1}, None) is None
    assert benchmark._gb(480e6) == "480 MB" and benchmark._gb(5.2e9) == "5.2 GB"
