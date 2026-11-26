# Ask Signal evals

39 questions about the **demo athlete**, asked as if today were Tuesday 17 November 2026 (`reference.TODAY`).

| Category | n | Example |
|---|---|---|
| lookup | 8 | "What was my resting heart rate yesterday?" |
| aggregate | 10 | "What was my total training load last week?" |
| compare | 4 | "How did my sleep score last week compare with the week before?" |
| trend | 2 | "How has my VO2 max changed over the last 3 months?" |
| tag | 2 | "Is my HRV different the day after I tag work stress?" |
| unanswerable | 5 | "What was my blood glucose yesterday?" |

Reference answers are **computed** from the demo data in [`reference.py`](reference.py), so they stay right if the demo athlete changes. `tests/test_evals.py` checks every reference still resolves.

## Run

```sh
cd backend
python -m evals.run --provider ollama --model qwen3:8b                      # local; needs Ollama running
python -m evals.run --provider anthropic --model claude-haiku-5-5 --limit 10  # needs ANTHROPIC_API_KEY
```

Each run writes `results/<provider>-<model>-<date>.json` (per-item answers, tools, scores, tokens) and prints a summary row.

## Scores

| Score | Meaning |
|---|---|
| **Correct** | A reference value appears in the answer (within 1% or 0.15). Unanswerable questions must say the data isn't available **and** quote no numbers. |
| **Grounded** | Every number in the answer is backed by tool output (Signal's own grounding check, after at most one repair turn). |
| **Tool choice** | One of the expected tools was called. |
| **$/question** | From token usage and list prices in `run.py`. Local models show "local". |

## Results

Local runs on a Windows laptop (Ollama 0.40.17), 22 Nov 2026:

| Run | Provider | Model | n | Correct | Grounded | Tool choice | p50 latency | $/question |
|---|---|---|---|---|---|---|---|---|
| Baseline | ollama | qwen3:8b | 31 | 61.3% | 100.0% | 100.0% | 8.7 s | local |
| After fixes | ollama | qwen3:8b | 31 | 93.5% | 100.0% | 100.0% | 8.5 s | local |
| 22 tools, 8 new questions (25 Nov) | ollama | qwen3:8b | 39 | **97.4%** | 100.0% | 97.4% | 10.0 s | local |

What changed between the two runs (from reading every failure in the baseline):

| Failure | Count | Fix |
|---|---|---|
| Eval bug: "The tools do not have access to…" wasn't recognised as a no-data reply | 4 | Wider no-data phrase list in `run.py` |
| Wrong dates: "Sunday" taken as the 14th, "last night" as yesterday | 3 | The question message lists weekday dates and says overnight values sit under the morning's date |
| No totals: "total training load" answered from the wrong view | 1 | `summarize_metric` returns `total` |
| Mood on tagged days needed the same day, not the day after | 1 | `tag_effect` description explains `lag_days=0` |
| Searched too short a window for the most recent run; mixed workout steps with daily steps | 2 | Two lines in the system prompt |
| Thinking left on: 121 s for one answer | all | `think: false` for thinking-capable Ollama models |

**Second round (25 Nov).** Six new tools, about 20 more metrics, and 8 new questions about them. The first run fell to 84.6% because the model reached for the new tools when an old one fitted: it answered "calories eaten" from calories *burned*, and gave weekly breakdowns when one average was asked for. Clearer tool descriptions, a "calories eaten isn't tracked" line, month names in the calendar, a hint when an activity search comes back empty, and a ready-made `summary` sentence from `correlate` brought it to 97.4%. One miss remains: "current VO₂ max" answered 52 from `get_today` instead of 51.2.

**Earlier still failing (2), since fixed by the wider calendar:** "last 4 weeks" and "last 14 days". The model reused the 30-day range from the calendar hints. Grounding passes because the numbers are real; they're just for the wrong window. This is the failure mode grounding can't catch.

**Caveat:** the fixes were made after reading failures on this same set, so 93.5% is optimistic. A fair next step is a held-out set of new questions written without looking at model outputs.
