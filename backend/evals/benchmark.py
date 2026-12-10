"""Compare local models on the same evals and the same machine: accuracy, grounding, speed and GPU fit.

    python -m evals.benchmark --models qwen3:4b,qwen3:8b,qwen3:14b --split dev --limit 40
    python -m evals.benchmark --models qwen3:8b --limit 3                     # smoke test
    python -m evals.benchmark --models qwen3:8b,llama3.1:8b --split all --sample 60 --seed 1

Models run one after another. Each is warmed up first (so the cold load isn't counted), answers the selected items
through ``evals.run``, and is then measured with Ollama's /api/ps (how much of it sits in GPU memory, its context)
and nvidia-smi when present. Between models the previous one is unloaded so it can't take GPU memory from the next.
Models that aren't downloaded are skipped, never pulled.

Writes results/benchmark-<date>.json (everything, including each model's eval summary) and
results/benchmark-<date>.md (the table for docs/HARDWARE.md).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

os.environ.setdefault("OLLAMA_URL", "http://127.0.0.1:11434")  # not localhost: on Windows that costs 2 s per call
# As in evals.run: a throwaway database and log, set before any app module reads them.
os.environ.setdefault("GARMIN_SIGNAL_DB", str(Path(tempfile.mkdtemp(prefix="signal-evals-")) / "evals.sqlite3"))
os.environ.setdefault("GARMIN_SIGNAL_LOG_FILE", str(Path(tempfile.gettempdir()) / "signal-evals.log"))

import requests  # noqa: E402

from app.agent.tools import TOOLS  # noqa: E402
from app.llm import agent, compact, engine, plan  # noqa: E402
from app.llm.base import prompt  # noqa: E402
from app.llm.ollama_provider import OllamaProvider  # noqa: E402

from . import run  # noqa: E402

try:  # model profiles (num_ctx / num_predict by model size) where the app has them
    from app.llm.ollama_provider import model_options
except ImportError:
    from app.llm.ollama_provider import NUM_CTX, NUM_PREDICT

    def model_options(model: str) -> dict[str, Any]:
        return {"num_ctx": NUM_CTX, "num_predict": NUM_PREDICT}


HERE = Path(__file__).resolve().parent


def ollama(path: str, body: dict | None = None, timeout: float = 10) -> dict[str, Any]:
    url = os.environ["OLLAMA_URL"].rstrip("/") + path
    response = requests.post(url, json=body, timeout=timeout) if body is not None else requests.get(url, timeout=timeout)
    response.raise_for_status()
    return response.json()


def pulled_models() -> dict[str, dict[str, Any]]:
    out = {}
    for m in ollama("/api/tags").get("models", []):
        for name in (m.get("name"), m.get("model")):
            if name:
                out[name] = m
                out.setdefault(name.removesuffix(":latest"), m)
    return out


def gpu_share(model: str) -> dict[str, Any]:
    """From /api/ps: the loaded model's total size, the part in VRAM and its context length."""
    try:
        loaded = ollama("/api/ps").get("models", [])
    except (requests.RequestException, ValueError):
        return {}
    entry = next((m for m in loaded if model in (m.get("name"), m.get("model"), str(m.get("name", "")).removesuffix(":latest"))), None)
    if not entry or not entry.get("size"):
        return {}
    size, vram = int(entry["size"]), int(entry.get("size_vram") or 0)
    return {"loaded_bytes": size, "vram_bytes": vram, "gpu_percent": round(100 * vram / size), "context_length": entry.get("context_length")}


def nvidia() -> dict[str, Any] | None:
    """GPU name and memory in MiB from nvidia-smi, or None without an NVIDIA GPU."""
    if not shutil.which("nvidia-smi"):
        return None
    try:
        line = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.used,memory.total,driver_version", "--format=csv,noheader,nounits"],
                              capture_output=True, text=True, timeout=10, check=True).stdout.strip().splitlines()[0]
    except (OSError, subprocess.SubprocessError, IndexError):
        return None
    name, used, total, driver = (p.strip() for p in line.split(","))
    return {"gpu": name, "memory_used_mib": int(used), "memory_total_mib": int(total), "driver": driver}


def unload(model: str) -> None:
    with contextlib.suppress(requests.RequestException, ValueError):
        ollama("/api/generate", {"model": model, "keep_alive": 0}, timeout=60)


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))]


def speed(timings_file: Path) -> dict[str, Any]:
    """Writing and reading speed from the agent's own timing log for this model's run."""
    rows = []
    if timings_file.exists():
        for line in timings_file.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    summaries = [r.get("summary") or {} for r in rows]
    out_tok = sum(s.get("output_tokens", 0) for s in summaries if s.get("generate_ms"))
    gen_ms = sum(s.get("generate_ms", 0) for s in summaries if s.get("output_tokens"))
    in_tok = sum(s.get("input_tokens", 0) for s in summaries if s.get("prompt_ms"))
    prompt_ms = sum(s.get("prompt_ms", 0) for s in summaries if s.get("input_tokens"))
    return {"tokens_per_s": round(out_tok / (gen_ms / 1000), 1) if gen_ms else None,
            "prompt_tokens_per_s": round(in_tok / (prompt_ms / 1000)) if prompt_ms else None,
            "mean_output_tokens": round(statistics.fmean(s.get("output_tokens", 0) for s in summaries)) if summaries else None}


def bench_model(model: str, info: dict[str, Any], eval_args: list[str], workdir: Path) -> dict[str, Any]:
    safe = model.replace(":", "_").replace("/", "_")
    details = info.get("details") or {}
    out: dict[str, Any] = {"model": model, "disk_bytes": info.get("size"), "parameter_size": details.get("parameter_size"),
                           "quantization": details.get("quantization_level"), "options": model_options(model)}
    provider = OllamaProvider(model, os.environ["OLLAMA_URL"])
    try:
        requested = eval_args[eval_args.index("--engine") + 1] if "--engine" in eval_args else "auto"
        out["engine"] = engine.choose(provider, requested)
        if out["engine"] == "compact":  # a tiny model may lack tool support; warm it with the plan prompt instead
            started = time.perf_counter()
            provider.plan(prompt(compact.system_for(model)), compact.question_message("hi"), plan.schema())
            out["warmup"] = {"server_ms": round((time.perf_counter() - started) * 1000, 1)}
        else:
            out["warmup"] = provider.warm_up(prompt("ask_system.md"), list(TOOLS.values()))
    except Exception as exc:  # a model that can't call tools fails here; record it and move on
        out["error"] = f"{type(exc).__name__}: {exc}"
        return out
    agent.TIMINGS_FILE = workdir / f"{safe}-timings.jsonl"
    results_file = workdir / f"{safe}.json"
    code = run.main(["--provider", "ollama", "--model", model, "--out", str(results_file), *eval_args])
    if code != 0 or not results_file.exists():
        out["error"] = f"evals.run exited {code}"
        return out
    results = json.loads(results_file.read_text(encoding="utf-8"))
    latencies = [r["latency_ms"] for r in results["items"] if "latency_ms" in r]
    out.update(summary=results["summary"], latency_p50_ms=percentile(latencies, 50), latency_p95_ms=percentile(latencies, 95),
               **speed(agent.TIMINGS_FILE), **gpu_share(model), nvidia=nvidia(), results_file=str(results_file))
    return out


def _gb(value: Any) -> str:
    if not isinstance(value, (int, float)):
        return "-"
    return f"{value / 1e9:.1f} GB" if value >= 1e9 else f"{value / 1e6:.0f} MB"


def within_budget(model: dict[str, Any], max_mb: float | None) -> bool | None:
    """Whether the loaded model (weights + KV cache + compute buffers, Ollama's /api/ps size) fits ``max_mb``; None if unknown."""
    if not max_mb or not isinstance(model.get("loaded_bytes"), (int, float)):
        return None
    return model["loaded_bytes"] / 1e6 <= max_mb


def _budget(model: dict[str, Any], max_mb: float | None) -> str:
    ok = within_budget(model, max_mb)
    return "-" if ok is None else ("pass" if ok else "**over**")


def _s(ms: Any) -> str:
    return f"{ms / 1000:.1f} s" if isinstance(ms, (int, float)) else "-"


def markdown(report: dict[str, Any]) -> str:
    host = report["host"]
    gpu = host.get("nvidia") or {}
    lines = [f"# Model benchmark, {report['date']}", "",
             f"Machine: {host['platform']}, {gpu.get('gpu', 'no NVIDIA GPU')}"
             + (f" ({gpu['memory_total_mib'] / 1024:.0f} GB VRAM, driver {gpu['driver']})" if gpu else "")
             + f", Ollama {host.get('ollama_version', '?')}. Evals: `{' '.join(report['eval_args']) or 'all items'}`.", "",
             "| Model | Params · quant | On disk | n | Correct (95% CI) | Grounded | Tool choice | p50 | p95 | Writing tok/s | GPU share | Loaded size | Context | "
             f"Budget{' ≤ ' + str(report['max_mb']) + ' MB' if report.get('max_mb') else ''} |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for m in report["models"]:
        if "summary" not in m:
            lines.append(f"| {m['model']} | {m.get('parameter_size') or '-'} · {m.get('quantization') or '-'} | {_gb(m.get('disk_bytes'))} | "
                         f"skipped: {m.get('error', 'not run')} | | | | | | | | | | |")
            continue
        s = m["summary"]
        lo, hi = s.get("correct_ci95", (0, 0))
        lines.append(f"| {m['model']} | {m.get('parameter_size') or '-'} · {m.get('quantization') or '-'} | {_gb(m.get('disk_bytes'))} | {s['n']} | "
                     f"{s['correct_pct']}% ({lo}–{hi}) | {s['grounded_pct']}% | {s['tool_selection_pct']}% | {_s(m.get('latency_p50_ms'))} | "
                     f"{_s(m.get('latency_p95_ms'))} | {m.get('tokens_per_s') or '-'} | "
                     f"{str(m['gpu_percent']) + '%' if m.get('gpu_percent') is not None else '-'} | {_gb(m.get('loaded_bytes'))} | "
                     f"{m.get('context_length') or m['options']['num_ctx']} | {_budget(m, report.get('max_mb'))} |")
    lines += ["", "Correct, Grounded and Tool choice as in [evals/README.md](../README.md#scores). Latency is per question, after a warm-up. "
              "Writing tok/s is output tokens per second of generation (Ollama's eval_duration). GPU share is `size_vram / size` from "
              "Ollama's /api/ps after the run; below 100% part of the model ran on the CPU. Loaded size is /api/ps `size`: weights, KV cache and "
              "compute buffers, the figure the memory budget is checked against."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models", required=True, help="comma-separated Ollama models, e.g. qwen3:4b,qwen3:8b")
    parser.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    parser.add_argument("--limit", type=int, help="first N items (after the split)")
    parser.add_argument("--sample", type=int, help="random N items (after the split), the same for every model")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, help="report path without extension (default results/benchmark-<date>)")
    parser.add_argument("--keep-loaded", action="store_true", help="don't unload a model before the next one starts")
    parser.add_argument("--engine", choices=["auto", "compact", "agent"], default="auto", help="Ask engine to run (see evals.run)")
    parser.add_argument("--max-mb", type=float, help="memory budget: exit 2 when a model's loaded size (/api/ps) is above it")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    eval_args = ([] if args.split == "all" else ["--split", args.split]) + (["--limit", str(args.limit)] if args.limit else []) \
        + (["--sample", str(args.sample), "--seed", str(args.seed)] if args.sample else []) + ["--engine", args.engine]
    try:
        available = pulled_models()
        version = ollama("/api/version").get("version")
    except (requests.RequestException, ValueError) as exc:
        print(f"Ollama isn't reachable at {os.environ['OLLAMA_URL']}: {exc}", file=sys.stderr)
        return 1
    workdir = Path(tempfile.mkdtemp(prefix="signal-benchmark-"))
    report: dict[str, Any] = {"date": datetime.now(UTC).strftime("%Y-%m-%d"), "eval_args": eval_args, "models": [], "max_mb": args.max_mb,
                              "host": {"platform": f"{platform.system()} {platform.release()}", "ollama_version": version, "nvidia": nvidia()}}
    for i, model in enumerate(models):
        if model not in available:
            print(f"\n== {model}: not downloaded, skipped (run `ollama pull {model}` first)", file=sys.stderr)
            report["models"].append({"model": model, "error": "not downloaded"})
            continue
        print(f"\n== {model} ({i + 1}/{len(models)})", file=sys.stderr)
        report["models"].append(bench_model(model, available[model], eval_args, workdir))
        if not args.keep_loaded and i < len(models) - 1:
            unload(model)

    base = args.out or HERE / "results" / f"benchmark-{datetime.now(UTC):%Y%m%d}"
    base.parent.mkdir(parents=True, exist_ok=True)
    base.with_suffix(".json").write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    table = markdown(report)
    base.with_suffix(".md").write_text(table, encoding="utf-8")
    print("\n" + table)
    print(f"Report: {base.with_suffix('.md')} and .json")
    over = [m["model"] for m in report["models"] if within_budget(m, args.max_mb) is False]
    if over:
        print(f"Over the {args.max_mb:.0f} MB budget: {', '.join(over)}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
