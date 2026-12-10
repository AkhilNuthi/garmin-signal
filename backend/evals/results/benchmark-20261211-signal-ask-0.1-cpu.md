# Model benchmark, 2026-12-10

Machine: Windows 11, **CPU only**: AMD Ryzen 5 9600X 6-Core Processor (GPU hidden with `CUDA_VISIBLE_DEVICES=-1` and `OLLAMA_VULKAN=0`), Ollama 0.40.21, `OLLAMA_NUM_PARALLEL=1`. Evals: `--split heldout --engine compact`.

| Model | Params · quant | On disk | n | Correct (95% CI) | Grounded | Tool choice | p50 | p95 | Writing tok/s | GPU share | Loaded size | Context | Budget ≤ 500.0 MB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| signal-ask:0.1 | 268.10M · Q8_0 | 292 MB | 84 | 96.4% (89.9–98.8) | 98.8% | 96.4% | 0.5 s | 0.8 s | 77.9 | 0% | 308 MB | 2048 | pass |

Correct, Grounded and Tool choice as in [evals/README.md](../README.md#scores). Latency is per question, after a warm-up. Writing tok/s is output tokens per second of generation (Ollama's eval_duration). GPU share is `size_vram / size` from Ollama's /api/ps after the run; below 100% part of the model ran on the CPU. Loaded size is /api/ps `size`: weights, KV cache and compute buffers, the figure the memory budget is checked against.
