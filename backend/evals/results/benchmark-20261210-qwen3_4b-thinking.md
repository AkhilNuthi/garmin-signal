# Model benchmark, 2026-12-09

Machine: Windows 11, NVIDIA GeForce RTX 4060 (8 GB VRAM, driver 610.88), Ollama 0.40.21. Evals: `--split heldout --sample 60 --seed 1`.

| Model | Params · quant | On disk | n | Correct (95% CI) | Grounded | Tool choice | p50 | p95 | Writing tok/s | GPU share | Loaded size | Context |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| qwen3:4b | 4.0B · Q4_K_M | 2.5 GB | 60 | 89.8% (79.5–95.3) | 98.3% | 93.3% | 26.8 s | 52.6 s | 58.8 | 100% | 3.6 GB | 12288 |

Correct, Grounded and Tool choice as in [evals/README.md](../README.md#scores). Latency is per question, after a warm-up. Writing tok/s is output tokens per second of generation (Ollama's eval_duration). GPU share is `size_vram / size` from Ollama's /api/ps after the run; below 100% part of the model ran on the CPU.
