# Model benchmark, 2026-12-10

Machine: Windows 11, NVIDIA GeForce RTX 4060 (8 GB VRAM, driver 610.88), Ollama 0.40.21. Evals: `--split heldout --engine compact`.

| Model | Params · quant | On disk | n | Correct (95% CI) | Grounded | Tool choice | p50 | p95 | Writing tok/s | GPU share | Loaded size | Context | Budget ≤ 500.0 MB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| gemma3:270m | 268.10M · Q8_0 | 292 MB | 84 | 39.8% (29.9–50.5) | 100.0% | 96.4% | 0.2 s | 0.7 s | 208.7 | 100% | 306 MB | 2048 | pass |
| functiongemma:270m | 268.10M · Q8_0 | 301 MB | 84 | 19.3% (12.2–29.0) | 100.0% | 94.0% | 0.4 s | 0.7 s | 284.2 | 100% | 306 MB | 2048 | pass |
| hf.co/LiquidAI/LFM2-350M-GGUF:Q8_0 | 354M · Q8_0 | 379 MB | 84 | 42.2% (32.1–52.9) | 100.0% | 85.7% | 0.1 s | 0.3 s | 431.5 | 100% | 410 MB | 2048 | pass |
| hf.co/LiquidAI/LFM2.5-350M-GGUF:Q8_0 | 354M · Q8_0 | 379 MB | 84 | 37.3% (27.7–48.1) | 96.4% | 85.7% | 0.2 s | 0.3 s | 331.6 | 100% | 410 MB | 2048 | pass |
| qwen3:0.6b | 751.63M · Q4_K_M | 523 MB | 84 | 43.4% (33.2–54.1) | 100.0% | 83.3% | 0.2 s | 0.5 s | 260.8 | 100% | 574 MB | 2048 | **over** |
| granite4:350m | 352.38M · BF16 | 708 MB | 84 | 38.6% (28.8–49.3) | 100.0% | 72.6% | 0.1 s | 0.8 s | 231.8 | 100% | 749 MB | 2048 | **over** |

Correct, Grounded and Tool choice as in [evals/README.md](../README.md#scores). Latency is per question, after a warm-up. Writing tok/s is output tokens per second of generation (Ollama's eval_duration). GPU share is `size_vram / size` from Ollama's /api/ps after the run; below 100% part of the model ran on the CPU. Loaded size is /api/ps `size`: weights, KV cache and compute buffers, the figure the memory budget is checked against.
