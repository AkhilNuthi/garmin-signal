# Hardware for the local model

Ask Signal and the weekly report run on a local model through [Ollama](https://ollama.com) by default. Since 0.10.0 the default is **signal-ask**, a compact model that needs about 300 MB of memory and **no GPU**. This page says which model to pick for your computer, and shows the memory arithmetic behind that advice so you can check it for other models.

Numbers are labelled:

- **Measured**: from this project's own runs, with the machine and date.
- **Estimate**: worked out from the model's architecture and file size, or from typical published speeds. Not yet measured on Signal's evals.

## Pick a tier

| Your computer | Model | Why | Expect |
|---|---|---|---|
| **Any computer, no GPU needed** (4 GB RAM is plenty) | `signal-ask:0.1` (default) | 268M parameters, 306 MB loaded with its context. It only plans which lookups to run; code runs them and writes the answer from templates ([compact engine](AI_ARCHITECTURE.md#compact-engine)). | **Measured** (Dec 2026): 96% correct on held-out questions, 0.5 s per question on a Ryzen 5 9600X with the GPU hidden, 0.1 s on an RTX 4060. Answers are plain, and general questions are answered only from Signal's research library. |
| **CPU only, 16 GB RAM** | `qwen3:4b` (patient), or Claude (opt-in) | 4B fits (2.5 GB of weights plus ~1 GB of context) and, with its thinking mode on, got 90% of held-out questions right (see below). | **Measured** on a GPU: ~27 s per question, because it reasons before answering. **Estimate** on a CPU: a minute or more per question. Claude is the fast choice here. |
| **NVIDIA GPU, 8 GB** (e.g. RTX 4060, 3070, 2080) | `qwen3:8b` (the Large preset) | Fits entirely in VRAM at a 12k context, with flash attention and a q8 KV cache. Writes its own answers and also answers general questions. | **Measured** (RTX 4060 laptop, Dec 2026): 85% correct, p50 2.4 s per question, ~40 tokens/s. |
| **Apple Silicon, 16 GB+** (M1–M4) | `qwen3:8b`; `qwen3:14b` from 24 GB | Memory is shared; macOS lets the GPU use roughly two thirds to three quarters of it, so 16 GB gives ~11 GB for the model. | **Estimate:** 15–30 tokens/s for 8B on M-series Pro/Max chips, lower on base chips. |
| **NVIDIA GPU, 12–16 GB** (e.g. RTX 4070, 4060 Ti 16 GB, 3080) | `qwen3:14b` | ~9.3 GB of weights plus ~1–2 GB of context; 12 GB needs the q8 KV cache, 16 GB is comfortable. | **Measured** accuracy 95% (vs 85% for 8B). Speed on a 12–16 GB card is an **estimate**: fully on the GPU, a few seconds per question. On an 8 GB card it spills to the CPU and takes ~21 s. |
| **Any computer** | Claude (opt-in) | No local model needed. Your questions and the numbers that answer them are sent to Anthropic; Settings and every answer say so. | Depends on the network; costs a little per question (see [evals](../backend/evals/README.md#scores)). |

Whatever the tier, set `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` on the Ollama server ([how](../README.md#ai-features)). Settings → AI assistants shows how much of the model is on the GPU; below 100%, answers slow down several times.

Signal picks the context size and answer cap from the model's size (the profile table in [AI_ARCHITECTURE.md](AI_ARCHITECTURE.md)), and `OLLAMA_NUM_CTX` / `OLLAMA_NUM_PREDICT` override them.

## The memory arithmetic

Memory for a local model is roughly **weights + KV cache + a working buffer**.

**Weights.** The downloaded file, already quantised (`Q4_K_M`: about 5 bits per weight on average, e.g. 5.23 GB for qwen3:8b's 8.2B parameters). Measured file sizes from `ollama list`: qwen3:4b 2.50 GB, qwen3:8b 5.23 GB. qwen3:14b is ~9.3 GB (estimate from the Ollama library listing).

**KV cache.** For every token in the context, each layer stores a key and a value vector for each KV head:

```
KV bytes = 2 (K and V) × layers × KV heads × head dim × bytes per value × context tokens
```

For **qwen3:8b** (36 layers, 8 KV heads, head dim 128) at Signal's **12,288-token** context:

| KV cache type | Bytes per value | Per token | At 12,288 tokens |
|---|---|---|---|
| `f16` (Ollama's default) | 2 | 2 × 36 × 8 × 128 × 2 = 147,456 B (144 KiB) | 1.81 GB |
| `q8_0` | 1.0625 (32 values in 34 bytes) | 78,336 B (76.5 KiB) | 0.96 GB |

So the q8 cache saves ~0.85 GB, about one sixth of an 8 GB card, at a small precision cost. It only applies with flash attention on.

The same formula for the other tiers (estimates):

| Model | Layers × KV heads × head dim | KV at 12k, f16 | KV at 12k, q8_0 | Weights | Total before buffers, q8_0 |
|---|---|---|---|---|---|
| qwen3:4b | 36 × 8 × 128 | 1.81 GB | 0.96 GB | 2.50 GB | ~3.5 GB |
| qwen3:8b | 36 × 8 × 128 | 1.81 GB | 0.96 GB | 5.23 GB | ~6.2 GB |
| qwen3:14b | 40 × 8 × 128 | 2.01 GB | 1.07 GB | ~9.3 GB | ~10.4 GB |

**Working buffer.** Ollama adds a compute buffer of a few hundred MB to about 1 GB, depending on the context and batch size, and Windows or macOS keep some VRAM for the desktop. That is why an 8 GB card has about 7 GB to give.

**Measured on the RTX 4060 (8 GB), qwen3:8b at 12k context:** Ollama 0.40.21's `/api/ps` reports 5.96 GB loaded, **100% on the GPU** (Dec 2026). Before the context was cut from 16k to 12k it ran 20% on the CPU, and at 12k with the default f16 cache 13% (Nov 2026, [AI_ARCHITECTURE.md](AI_ARCHITECTURE.md#speed)).

**Why not a smaller context?** The system prompt and tool definitions are ~6k tokens and a question with a few tool calls reaches ~9k. Below 12k, Ollama silently drops the start of the conversation.

## Benchmark results

### Compact model

**Measured** on 11 Dec 2026, Ollama 0.40.21, all 84 **held-out** questions, `--engine compact`. Reports: [GPU](../backend/evals/results/benchmark-20261211-signal-ask-0.1.md), [CPU only](../backend/evals/results/benchmark-20261211-signal-ask-0.1-cpu.md); before fine-tuning: [zero-shot bake-off](../backend/evals/results/benchmark-20261210-compact-zeroshot.md).

| Model | Params · quant | n | Correct (95% CI) | Grounded | p50 | Loaded size | Runs on |
|---|---|---|---|---|---|---|---|
| **signal-ask:0.1** | 268M · Q8_0 | 84 | **96.4%** (89.9–98.8) | 98.8% | 0.1 s | 306 MB | RTX 4060 |
| **signal-ask:0.1** | 268M · Q8_0 | 84 | **96.4%** (89.9–98.8) | 98.8% | **0.5 s** | 308 MB | CPU only (Ryzen 5 9600X) |
| gemma3:270m, not fine-tuned | 268M · Q8_0 | 84 | 39.8% | ~100% | 0.1 s | 306 MB | RTX 4060 |
| qwen3:0.6b, not fine-tuned | 0.6B · Q4_K_M | 84 | 43.4% | ~100% | 0.4 s | 574 MB (over the 500 MB budget) | RTX 4060 |

- The generated questions all pass (62 of 62); the misses are in the human-written edge cases (18 of 21): "steps so far this week", "last night versus the night before" and a long, rambling question.
- Fine-tuning is what makes a model this small work: the same base model scored 40% before it.
- The budget is checked against Ollama's `/api/ps` loaded size (weights, context and working buffers): `--max-mb 500` fails the run if a model goes over.

### Large models (agent engine)

Run the same evals across models on your machine:

```sh
cd backend
python -m evals.benchmark --models qwen3:4b,qwen3:8b,qwen3:14b --split heldout --sample 60 --seed 1
```

It warms each model up, runs the evals, reads the GPU share from Ollama and VRAM from `nvidia-smi`, unloads it before the next, and writes `backend/evals/results/benchmark-<date>.md` and `.json`. Models that aren't downloaded are skipped.

**Measured** on 9 Dec 2026: RTX 4060 laptop (8 GB), Windows 11, Ollama 0.40.21 with flash attention and a q8_0 KV cache, 60 **held-out** questions (never used to tune the prompt), same sample for every model. Full reports: [benchmark-20261209.md](../backend/evals/results/benchmark-20261209.md), and for 4B with thinking on, [benchmark-20261210-qwen3_4b-thinking.md](../backend/evals/results/benchmark-20261210-qwen3_4b-thinking.md).

| Model | Params · quant | n | Correct (95% CI) | Grounded | Tool choice | p50 | p95 | Writing tok/s | GPU share | Loaded size |
|---|---|---|---|---|---|---|---|---|---|---|
| qwen3:4b, thinking off | 4.0B · Q4_K_M | 60 | 49.2% (36.8–61.6) | 51.7% | 53.3% | 13.0 s | 24.6 s | 59.0 | 100% | 3.6 GB |
| **qwen3:4b, thinking on** (the default for small models) | 4.0B · Q4_K_M | 60 | **89.8%** (79.5–95.3) | 98.3% | 93.3% | 26.8 s | 52.6 s | 58.8 | 100% | 3.6 GB |
| **qwen3:8b** | 8.2B · Q4_K_M | 60 | **84.7%** (73.5–91.8) | 98.3% | 100% | **2.4 s** | 7.1 s | 39.9 | 100% | 6.0 GB |
| qwen3:14b | 14.8B · Q4_K_M | 60 | **94.9%** (86.1–98.3) | 96.7% | 100% | 20.9 s | 40.7 s | 5.4 | 58% | 10.6 GB |

What it shows:

- **qwen3:8b is the right default for an 8 GB GPU**: it fits entirely in VRAM, answers in about 2.4 s, and gets 85% right.
- **qwen3:14b is the most accurate (95%)**, but on 8 GB only 58% of it fits on the GPU, so it is ~9× slower. On a 12–16 GB card it should fit fully and keep most of that accuracy at a usable speed (estimate).
- **qwen3:4b needs its thinking mode.** With thinking off it still reasons, but as plain text in the answer, and it never calls a tool: 49% correct. With thinking on (the `small` profile's default since 0.9.0; `OLLAMA_THINK` overrides), the reasoning moves to Ollama's separate field and the tool calls go through: 90% correct, as accurate as 8B, but ~11× slower per answer because of the reasoning it writes first. It's a workable choice for a machine that can't run 8B, if you don't mind waiting.
