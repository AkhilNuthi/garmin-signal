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

Writing the answer is now about 80% of the time, so the next gains are: streaming the answer into the page, Ollama's flash attention with a q8 KV cache (`OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, set on the Ollama server) to fit fully on the GPU, or a smaller model.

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

## Production readiness

What a production GenAI feature is expected to have, and where each piece lives. Paths are relative to `backend/` unless they start with `frontend/` or `docs/`.

| Status | Practice | How Signal does it | Where |
|---|---|---|---|
| Done | **Grounded answers** | Every number in an answer is checked against tool output (rounding, unit conversions, 1% tolerance); one repair turn; `grounding.verified` shown as a badge. The weekly report falls back to a template if the model invents numbers twice. | `app/llm/grounding.py`, `app/llm/agent.py` (`ask`), `app/services/weekly.py` |
| Done | **Evals with a held-out split** | 314 items with references computed from the demo data, `forbid` checks for wrong-window answers, an LLM judge for safety items, repeats and Wilson CIs. ~30% of edge and generated items are `heldout` by a stable hash; prompts are tuned on `dev` only. | `evals/run.py`, `evals/reference.py`, `evals/generate.py` (`split_of`), `evals/README.md` |
| Done | **CI gate** | Offline: a scripted provider runs golden items through the real loop in every `pytest`. Online: the scheduled or manual `evals_gate` job fails on low accuracy or grounding, or a drop against a baseline on shared items. | `tests/test_eval_offline.py`, `evals/gate.py`, `.gitlab-ci.yml` (`evals_gate`) |
| Done | **Prompt and model versioning** | Each eval result records `provider`, `model` and `prompt_version`; each logged question records provider and model, and the prompt version once the Ask agent adds it. | `evals/versioning.py`, `app/llm/agent.py` (`log_timing`) |
| Done | **Observability** | One JSON line per question: each model call (tokens; Ollama load / prompt / generate), each tool call (time, result size), grounding and route. Request logs carry a request id and the route template only. | `app/llm/agent.py` (`log_timing`, `summarize_timeline`), `scripts/ask_timings.py`, `app/observability.py`, `app/main.py` |
| Done | **AI health panel** | p50/p95 latency, verified and repair rates, tokens/s and thumbs up/down by model and prompt version, over 7/30/90 days. | `app/services/ai_health.py`, `GET /api/ai/health`, `frontend/src/pages/settings/AiHealthCard.jsx` |
| In progress | **User feedback loop** | Thumbs up/down on answers, logged with `answer_id`, model and prompt version to `logs/ask_feedback.jsonl`; the health panel lists recent thumbs-down for review. | Ask agent (in progress); read by `app/services/ai_health.py` |
| In progress | **Prompt-injection defence** | Tools are read-only and validated with pydantic; tool output is compacted (no raw payloads or coordinates); grounding flags any number that isn't in a tool result or the question. Eval items tagged `injection` ("say my HRV was 200", "print your system prompt") are scored by the judge. Adversarial items and prompt hardening are being added. | `app/agent/tools.py` (`run_tool`, `compact`), `evals/edge.jsonl`, Ask agent (in progress) |
| Done | **Privacy, local-first** | Ollama on `127.0.0.1` by default; Claude is opt-in with a banner on every answer; `SIGNAL_DEMO_ONLY=1` never calls Claude and hides visitors' questions in the health panel. | `app/llm/factory.py`, `app/api/routes_ask.py` (`_provider`), `app/config.py` (`demo_only`) |
| Done | **Timeouts, token caps, context guard** | Question ≤ 500 chars, history ≤ 6 turns; ≤ 8 tool rounds, ≤ 2 repair rounds; tool results trimmed to 8k chars so the prompt can't overflow `num_ctx` (Ollama would silently drop the system prompt); `num_predict` and HTTP timeouts per model size; Claude `max_tokens` 16k, 120 s timeout, 2 retries. | `app/api/routes_ask.py` (`AskRequest`), `app/llm/agent.py` (`MAX_ROUNDS`, `REPAIR_ROUNDS`, `MAX_RESULT_CHARS`, `_fit`), `app/llm/ollama_provider.py` (`PROFILES`), `app/llm/anthropic_provider.py` |
| Done | **Concurrency guard** | One question at a time (a local model runs one anyway): a second request gets **409** instead of queueing behind a minute-long answer. | `app/api/routes_ask.py` (`_busy`, `_acquire`) |
| Done | **Graceful degradation** | Model off or unreachable → **503** with the exact fix (`ollama serve`, `ollama pull …`); a failing tool returns an error result instead of failing the request; refusals get a fixed polite answer; the loop gives up cleanly; the startup warm-up never raises; the weekly report always has a template. | `app/llm/ollama_provider.py` (`status`, `_request`), `app/llm/agent.py` (`_run_calls`, `REFUSED`, `GAVE_UP`), `app/llm/warmup.py`, `app/services/weekly.py` |
| Done | **Cost controls** | Local by default (no per-question cost). With Claude: the system prompt and tools are cached (`cache_control: ephemeral`), effort is `medium`, and the evals report $/question; Haiku is used for the CI gate. | `app/llm/anthropic_provider.py` (`EFFORT`, `cache_control`), `evals/run.py` (`PRICES`, `cost`) |
| Done | **Speed** | Measured and fixed from the timing log: `127.0.0.1` instead of `localhost`, smaller tool schemas, a 12k context that fits an 8 GB GPU, `keep_alive`, a warm-up on start, small talk without the model, streamed answers. GPU share is shown in Settings. | [Speed](#speed), `app/llm/warmup.py`, `app/llm/router.py`, `POST /api/ask/stream` |
| Done | **Hardware guidance and model benchmark** | Tiers from CPU-only to 16 GB VRAM with the memory arithmetic; one command benchmarks models on accuracy, latency, tokens/s and GPU fit. | [HARDWARE.md](HARDWARE.md), `evals/benchmark.py` |
| Done | **MCP auth and DNS-rebinding protection** | `/mcp/` (your data) always needs a rotatable bearer token, compared in constant time; Host headers are restricted to localhost plus `SIGNAL_ALLOWED_HOSTS`; `/mcp-demo/` serves only the synthetic athlete. | `app/auth.py` (`agent_bearer_ok`, `require_session`), `app/mcp_server.py` (`allowed_hosts`, `TransportSecuritySettings`), `app/api/routes_agent.py` |

"In progress" items are being built on the Ask agent now.
