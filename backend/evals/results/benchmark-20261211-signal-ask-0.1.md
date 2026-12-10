# Model benchmark, 2026-12-10

Machine: Windows 11, NVIDIA GeForce RTX 4060 (8 GB VRAM, driver 610.88), Ollama 0.40.21. Evals: `--split heldout --engine compact`.

| Model | Params · quant | On disk | n | Correct (95% CI) | Grounded | Tool choice | p50 | p95 | Writing tok/s | GPU share | Loaded size | Context | Budget ≤ 500.0 MB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| signal-ask:0.1 | 268.10M · Q8_0 | 292 MB | 84 | 96.4% (89.9–98.8) | 98.8% | 96.4% | 0.1 s | 0.2 s | 414.0 | 100% | 306 MB | 2048 | pass |

Correct, Grounded and Tool choice as in [evals/README.md](../README.md#scores). Latency is per question, after a warm-up. Writing tok/s is output tokens per second of generation (Ollama's eval_duration). GPU share is `size_vram / size` from Ollama's /api/ps after the run; below 100% part of the model ran on the CPU. Loaded size is /api/ps `size`: weights, KV cache and compute buffers, the figure the memory budget is checked against.
