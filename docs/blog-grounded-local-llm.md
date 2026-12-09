# Blog outline: grounded health Q&A on a local LLM

Working title: **"My watch data, a local 8B model, and a rule: no number without a source"**

1. **Hook.** Garmin now sells AI insights in the cloud. I wanted the opposite: answers about my own data that run on my laptop, and that never make up a number.
2. **The trap.** Show a raw model answering "how did I sleep last week?" with a confident, wrong average.
3. **Design rule 1: models choose, code computes.** One read-only tool layer, with arithmetic tools so the model never sums. Show the `compare_periods` call and its JSON.
4. **Design rule 2: check every number.** The grounding checker: extraction, unit conversions, tolerance, one repair turn. Show a caught hallucination and its repair.
5. **One tool layer, three products.** The same tools power MCP (Claude Code can query my data), Ask and the weekly report.
6. **Evals, not vibes.** 314 questions (with a held-out split) and references computed from synthetic data. Table: local `qwen3:8b` vs Claude Haiku / Opus, covering correctness, grounded %, latency and cost per question. What failed and why (date resolution? tool choice?).
7. **Privacy as a feature.** Local by default; Claude opt-in with a banner; MCP behind a token; weather from the home city only.
8. **What's next.** N-of-1 experiments from journal tags, FIT-file run analysis.

Assets to capture: an Ask Signal GIF with Sources expanded, the eval table, the architecture diagram from [AI_ARCHITECTURE.md](AI_ARCHITECTURE.md), and a Claude Code session calling `summarize_metric` over MCP.
