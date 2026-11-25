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

## Providers

`llm/base.py` defines a `Provider` with `start(system, tools) → Session` and `complete(system, user)`. A `Session` keeps the provider's **own** message list instead of a lossy common format. That matters for Claude, whose thinking blocks must be sent back unchanged.

| | Ollama (default) | Claude (opt-in) |
|---|---|---|
| Where it runs | This computer | Anthropic's API |
| Privacy | Nothing leaves the machine | Question + tool results are sent to Anthropic; the UI says so |
| Settings | `OLLAMA_URL`, model (default `qwen3:8b`), `num_ctx` 16k, temperature 0 | model (default `claude-opus-5-5`), effort `medium`, system prompt cached, server-side refusal fallback |

## Grounding

`llm/grounding.py` extracts every number from the answer and checks it against every number in the tool results.

- **Skipped:** ISO dates, "10–16 Nov"-style dates, years, list markers, and 0/1/2/100.
- **Paces:** `m:ss` paces are converted to seconds.
- **Unit conversions:** the evidence set is expanded with seconds → minutes/hours, metres → km, speed → pace and km/h, and fractions → %.
- **Match:** a number is supported if some evidence value rounds to it at the answer's precision, or is within 1%.

If anything is unsupported, the model gets **one repair turn** listing the offending numbers. The response reports `grounding.verified`, and the UI shows "Numbers verified" or "Some numbers unverified".

The weekly report applies the same check against its facts JSON. If the model invents numbers twice, the deterministic template is stored instead, so a report is never wrong because of the model.

## Evals

[`backend/evals`](../backend/evals/README.md) holds 31 questions about the demo athlete with "today" frozen. They span lookups, aggregates, comparisons, trends, journal tags and five questions the data can't answer. Reference answers are **computed** from the demo data, not hard-coded. Each run scores correctness, tool choice, grounding, latency and cost per question, so models and prompt changes can be compared on the same footing.

## Privacy model

- Default: local model, local data, nothing sent anywhere.
- **Claude** is opt-in, with the key checked before saving and a banner on every answer.
- **MCP over your data** always needs a token. Host headers are checked against DNS rebinding.
- **Weather** sends only the home city's coordinates, rounded to about 1 km, and only when switched on.
- **`SIGNAL_DEMO_ONLY=1`** turns the app into a read-only public showcase that never calls Claude.
