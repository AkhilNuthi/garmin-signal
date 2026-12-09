# Model benchmark, 2026-12-09

Machine: Windows 11, NVIDIA GeForce RTX 4060 (8 GB VRAM, driver 610.88), Ollama 0.40.21. Evals: `--split heldout --sample 60 --seed 1`.

| Model | Params · quant | On disk | n | Correct (95% CI) | Grounded | Tool choice | p50 | p95 | Writing tok/s | GPU share | Loaded size | Context |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen3:4b | 4.0B · Q4_K_M | 2.5 GB | 60 | 49.2% (36.8–61.6) | 51.7% | 53.3% | 13.0 s | 24.6 s | 59.0 | 100% | 3.6 GB | 12288 |
| qwen3:8b | 8.2B · Q4_K_M | 5.2 GB | 60 | 84.7% (73.5–91.8) | 98.3% | 100.0% | 2.4 s | 7.1 s | 39.9 | 100% | 6.0 GB | 12288 |
| qwen3:14b | 14.8B · Q4_K_M | 9.3 GB | 60 | 94.9% (86.1–98.3) | 96.7% | 100.0% | 20.9 s | 40.7 s | 5.4 | 58% | 10.6 GB | 12288 |

Correct, Grounded and Tool choice as in [evals/README.md](../README.md#scores). Latency is per question, after a warm-up. Writing tok/s is output tokens per second of generation (Ollama's eval_duration). GPU share is `size_vram / size` from Ollama's /api/ps after the run; below 100% part of the model ran on the CPU.
