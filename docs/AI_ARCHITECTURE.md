# AI architecture

Signal's AI features (MCP, Ask Signal and the weekly report) are built so that a language model **never produces a number on its own**. Every number comes from deterministic code over your data, and every number a model writes is checked against that code's output before you see it.

```
                ┌──────────────── read-only tools (agent/tools.py) ────────────────┐
 SQLite / demo ─┤ get_today · get_recovery · summarize_metric · compare_periods ·  │
                │ tag_effect · get_activity_weather · get_weekly_report · …        │
                └──────┬──────────────────────┬──────────────────────┬─────────────┘
                       │                      │                      │
                MCP server               Ask Signal             Weekly report
              /mcp  /mcp-demo        llm/agent.py           services/weekly.py
           (any MCP client)     tool loop + grounding   facts → narrative + grounding
                                        │                      │
                                 ┌──────┴──────────────────────┴──────┐
                                 │ Provider: Ollama (local, default)  │
                                 │           Claude API (opt-in)      │
                                 └────────────────────────────────────┘
```

## One tool layer

`backend/app/agent/tools.py` defines each tool once: a name, a description written for a model, a pydantic argument model and a pure function over a `DataSource` (demo or live). Three consumers share it:

- **MCP** builds one MCP tool per entry. Its parameters are derived from the same pydantic model, so validation is identical everywhere.
- **Ask Signal** hands the same tools to the model.
- **The weekly report tool** exposes stored reports to MCP and Ask.

`run_tool` validates arguments, runs the tool and passes the result through `compact()`. That step drops raw Garmin payloads and anything that looks like a coordinate, and trims long lists so a small local model's context isn't flooded. Arithmetic tools (`summarize_metric`, `compare_periods`, `metric_by_period`, `top_days`, `correlate`, `tag_effect`) exist because models are unreliable at sums and averages and tools are not.

`lookup_science` searches a small, vetted research library (`agent/science.json`). Each entry is one claim with its citation, DOI and evidence strength. The search uses keyword scoring with no embeddings, so it works offline. The prompt allows citations only from its results. Because those results are tool output, the numbers they quote (sample sizes, thresholds) pass grounding like any other number. A model citing from memory gets flagged. To add research, add an entry to the JSON. `tests/test_science.py` checks its shape.

## Providers

`llm/base.py` defines a `Provider` with `start(system, tools) → Session` and `complete(system, user)`. A `Session` keeps the provider's **own** message list instead of a lossy common format. That matters for Claude, whose thinking blocks must be sent back unchanged.

| | Ollama (default) | Claude (opt-in) |
|---|---|---|
| Where it runs | This computer | Anthropic's API |
| Privacy | Nothing leaves the machine | Question + tool results are sent to Anthropic; the UI says so |
| Settings | `OLLAMA_URL`, model (default `qwen3:8b`), `num_ctx` 12k (`OLLAMA_NUM_CTX`), `keep_alive` 30m, `127.0.0.1` by default, temperature 0 | model (default `claude-opus-5-5`), effort `medium`, system prompt cached, server-side refusal fallback |

## Speed

Every question writes one line to `backend/logs/ask_timings.jsonl`: each model call (wall time, tokens, and Ollama's own load / prompt / generate split) and each tool call (time and result size). `python scripts/ask_timings.py` (from `backend/`) summarises it; `--last N` and `--slowest N` narrow it down.

What it showed on an RTX 4060 laptop (8 GB), 12 live questions:

| | Before | After |
|---|---|---|
| p50 per question | 14.0 s | 4.8 s |
| Share of time in the model | 99.9% | 99.7% |
| Tools + grounding | 0.1 s total | 0.1 s total |
| Generation speed | 16 tokens/s | 25 tokens/s |
| Prompt size | ~8,100 tokens | ~5,800 tokens |

Three fixes, in order of effect:

1. **`127.0.0.1`, not `localhost`.** On Windows, `localhost` tries IPv6 first and waits 2 s before falling back. That cost 2 s on every model call, 4 to 6 s per question, and was invisible in Ollama's own timings.
2. **Smaller tool definitions.** The metric list was repeated in 10 tool schemas. It now lives once, in `summarize_metric`, and the tools prompt went from ~7,200 to ~5,100 tokens.
3. **Fit the model on the GPU.** At a 16k context the 8B model ran 20% on CPU. At 12k (`OLLAMA_NUM_CTX`) it's 13%. `keep_alive` is 30 minutes so the model isn't reloaded between questions. When Signal starts it warms the model in the background (`llm/warmup.py`, off with `OLLAMA_WARMUP=0`): one request with the real system prompt, tools and `num_ctx`, so the first question skips the 10+ second cold load. Greetings and thanks are answered by `llm/router.py` without calling the model. It can also send only the tools a question's topic needs (`ASK_NARROW_TOOLS=1`), but this is off: measured on qwen3:8b it was ~1 s slower, because a changing tool list breaks Ollama's cached prompt prefix.

Writing the answer is now about 80% of the time, so the next gains are: streaming the answer into the page (done), keeping the whole model on the GPU, or a smaller model.

### Tuning Ollama

**Flash attention and a q8 KV cache** are Ollama *server* settings, so Signal can't set them per request: `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` in the environment of the Ollama process, then restart it (per-OS commands in the [README](../README.md#ai-features)). The bundled `ollama` service in `docker-compose.yml` sets both. An 8-bit KV cache roughly halves the context's memory (qwen3:8b at 12k tokens: 36 layers × 8 KV heads × 128 dims × 2 (K and V) × 12,288 tokens ≈ 1.8 GB at fp16, ≈ 0.96 GB at q8_0) at a small precision cost; it only takes effect with flash attention on. Not yet benchmarked on Signal's evals.

**GPU share.** `GET /api/llm/status` reads Ollama's `/api/ps` and reports `gpu_percent` (`size_vram / size` of the loaded model), shown in Settings as "100% GPU". Below 100%, layers run on the CPU and generation slows several-fold; the status then carries a `gpu_hint` with the fixes. On the RTX 4060 (8 GB) qwen3:8b at 12k context reports 100% (5.96 GB).

**Clear failures.** When Ollama isn't running, the status and Ask's 503 say how to start it (`ollama serve` or the app; in Docker, `--profile local-ai`). When the model isn't pulled, they give the exact `ollama pull <model>` (and the `docker compose exec` form) and list the models that are.

**Model profiles** (`ollama_provider.PROFILES`). The size in the model tag picks the settings; `OLLAMA_NUM_CTX`, `OLLAMA_NUM_PREDICT` and `OLLAMA_TIMEOUT_S` override them:

| Profile | Models | `num_ctx` | `num_predict` | Timeout | Why |
|---|---|---|---|---|---|
| small (≤ 5B) | qwen3:4b, qwen3:1.7b | 12,288 | 600 | 300 s | Usually on a CPU, where writing is slow: a shorter cap and more time. |
| medium (≤ 10B) | qwen3:8b, llama3.1:8b, tags without a size | 12,288 | 800 | 180 s | Measured default on an 8 GB GPU. |
| large (≤ 20B) | qwen3:14b | 12,288 | 1,000 | 240 s | Fits 12–16 GB of VRAM; the context stays at 12k so the KV cache doesn't push it off a 12 GB card. |
| xl (> 20B) | qwen3:30b, qwen3:32b | 16,384 | 1,000 | 300 s | Assumes a 24 GB GPU. |

The context doesn't go below 12k for any model: the system prompt and tool definitions alone are ~6k tokens and a multi-round question reaches ~9k.

## Grounding

`llm/grounding.py` extracts every number from the answer and checks it against every number in the tool results.

- **Skipped:** ISO dates, "10–16 Nov"-style dates, years, list markers, and 0/1/2/100.
- **Paces:** `m:ss` paces are converted to seconds.
- **Unit conversions:** the evidence set is expanded with seconds → minutes/hours, metres → km, speed → pace and km/h, and fractions → %.
- **Match:** a number is supported if some evidence value rounds to it at the answer's precision, or is within 1%.

If anything is unsupported, the model gets **one repair turn** listing the offending numbers. The response reports `grounding.verified`, and the UI shows "Numbers verified" or "Some numbers unverified".

The weekly report applies the same check against its facts JSON. If the model invents numbers twice, the deterministic template is stored instead, so a report is never wrong because of the model.

## Evals

[`backend/evals`](../backend/evals/README.md) holds 39 questions about the demo athlete with "today" frozen. They span lookups, aggregates, comparisons, trends, journal tags and five questions the data can't answer. Reference answers are **computed** from the demo data, not hard-coded. Each run scores correctness, tool choice, grounding, latency and cost per question, so models and prompt changes can be compared on the same footing.

## Privacy model

- Default: local model, local data, nothing sent anywhere.
- **Claude** is opt-in, with the key checked before saving and a banner on every answer.
- **MCP over your data** always needs a token. Host headers are checked against DNS rebinding.
- **Weather** sends only the home city's coordinates, rounded to about 1 km, and only when switched on.
- **`SIGNAL_DEMO_ONLY=1`** turns the app into a read-only public showcase that never calls Claude.
