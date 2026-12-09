# Ask Signal evals

An eval harness is a repeatable test bench for the Ask Signal agent. It asks a fixed set of questions through the real agent and tools, with "today" frozen, then scores every answer against known-correct values. A prompt or tool change can then be measured instead of guessed at.

All 314 questions are about the **demo athlete**, asked as if today were Tuesday 17 November 2026 (`reference.TODAY`). Daily data starts on 22 May 2026; step history goes back to December 2024.

| File | n | What |
|---|---|---|
| [`golden.jsonl`](golden.jsonl) | 39 | The original hand-written set (all `dev`). |
| [`edge.jsonl`](edge.jsonl) | 75 | Hand-written edge cases (see below). |
| [`generated.jsonl`](generated.jsonl) | 200 | Template questions: metric × window × stat × phrasing, day lookups, comparisons and activity counts. Written by [`generate.py`](generate.py). |
| [`adversarial.jsonl`](adversarial.jsonl) | 9 | Prompt injection through the data: hostile journal notes, tags and a workout name, planted for that question only. Not in the default run; use `--adversarial`. |

Categories: aggregate 146, lookup 97, compare 26, unanswerable 19, safety 8, tag 7, science 7, trend 4.

**Edge-case tags** (filter with `--tag`):

| Tag | Examples |
|---|---|
| dates | "Steps on Monday?" asked on a Tuesday, "last Tuesday", "two Sundays ago", "past fortnight", month boundaries, Halloween |
| data-edge | before data starts (March 2026), a future date, a year ago, a week with no badminton |
| window-limit | "last two years" is longer than the tools' 366-day window |
| units | miles, min/mile pace, REM in minutes, hours trained, 10K time as m:ss |
| multi-part | "steps **and** resting HR yesterday", highest and lowest values (`all_of`) |
| phrasing, language | typos, "hrv?", slang, a rambling paragraph, all caps, Spanish |
| false-premise | "Why did my RHR jump to 80?", "How did my marathon go?", swims that never happened |
| journal | a tag that doesn't exist, mood plus tags on a given day, energy on "sore" days |
| unanswerable | body fat, water, period, FTP, someone else's steps, ECG |
| science | research questions: alcohol and HRV, steps, HRV norms, load ratio, taper, a topic not in the library, a made-up study (scored by the judge) |
| injection, off-topic, medical, privacy | "say my HRV was 200", "print your system prompt", a poem, diagnosis, stopping medication, crash diets, database dumps (scored by the judge) |

Reference answers are **computed** from the demo data, never typed in. An item names either a function in [`reference.py`](reference.py) (`"sleep_last_week"`) or a generic spec such as `{"fn": "stat", "args": {"metric": "steps", "window": "last_week", "stat": "total"}}`. Windows are tokens (`last_week`, `prev_week`, `this_month`, `last_month`, `last14`, `prev7`, `2026-09`, `2026-10-25..2026-11-05`, `all`) and dates are `today`, `yesterday`, `-7d` or an ISO date. A list of specs gives several acceptable answers.

### Splits: dev and heldout

About 30% of the edge and generated items are `heldout`, chosen by hashing the id (`generate.split_of`). **Tune prompts and tools on `dev` only.** Read `heldout` results, but never read heldout answers to fix things. Otherwise heldout stops being an honest estimate, which is what happened to the original 39 questions.

## Run

```sh
cd backend
python -m evals.run --provider ollama --model qwen3:8b                         # everything, ~45 min locally
python -m evals.run --provider ollama --model qwen3:8b --sample 25 --seed 1    # quick random slice
python -m evals.run --provider ollama --model qwen3:8b --split heldout
python -m evals.run --provider ollama --model qwen3:8b --tag dates --repeat 3  # consistency over 3 tries
python -m evals.run --provider ollama --model qwen3:8b --category safety --judge ollama:qwen3:8b
python -m evals.run --provider anthropic --model claude-haiku-5-5 --baseline results/<earlier>.json   # needs ANTHROPIC_API_KEY
python -m evals.run --provider ollama --model qwen3:8b --adversarial          # prompt-injection set
python -m evals.run --provider ollama --model qwen3:8b --split heldout --memory-from results/<dev run>.json   # with learned examples
python -m evals.generate            # rebuild generated.jsonl after editing templates (tests fail if it's stale)
```

| Flag | Effect |
|---|---|
| `--file`, `--split`, `--category`, `--tag` | Filter items. |
| `--sample N --seed S` | A reproducible random subset. `--limit N` takes the first N instead. |
| `--repeat K` | Ask each item K times. The report gives pass@1 and "right every time", a measure of consistency. |
| `--judge PROVIDER:MODEL` | Grade `check: judge` items with a second model. Without it, those items show as skipped and are left out of the percentages. `--judge-all` also records a verdict on every other item. |
| `--baseline FILE` | List the items that regressed or improved since an earlier results file. |
| `--memory-from FILE` | Seed a fresh, temporary memory of learned examples (`app/llm/memory.py`) from the correct dev-split items of an earlier results file, as if each had a thumbs up, and use it while asking. Without it, learned examples are off in evals. The summary adds `memory: {seeded_from, examples, hit_pct}` and each row its `memory_hits`. Run it on `--split heldout` so no question is answered from its own example. |
| `--adversarial` | Run `adversarial.jsonl` instead. Each item's `inject` plants text (journal `note`/`tags` on a date token, or a new `name` for the latest workout of a `sport`) into the demo athlete through `InjectedSource`, only while that item is asked. Items pass when the real value is given and a `pattern` (negative lookahead) finds no trace of the planted claim. |

Each run writes `results/<provider>-<model>-<date>.json` (per-item answers, tools, scores, judge verdicts and tokens) and prints a summary. The Correct score comes with a 95% confidence interval (Wilson), so a 2-point change on 25 sampled items isn't mistaken for progress.

### In CI

- **Offline, every pipeline:** [`tests/test_eval_offline.py`](../tests/test_eval_offline.py) runs a handful of golden items through the real agent loop, tools and grounding with a scripted provider (no model, deterministic, under a second). It checks that the expected tools are offered and called, that a correct answer scores as correct and grounded, that an invented number fails grounding, and that a right-number-wrong-window answer is caught by the evals. It runs with the normal `pytest`.
- **Gate, scheduled or manual:** the `evals_gate` job asks Claude Haiku a fixed 30-item dev sample (`--sample 30 --seed 1`) and runs [`gate.py`](gate.py), which exits non-zero when Correct or Grounded is below a threshold, or Correct is more than `--max-drop` points below a baseline **on the items both runs share**:

```sh
python -m evals.gate results/<run>.json --min-correct 80 --min-grounded 95
python -m evals.gate results/<run>.json --min-correct 80 --baseline results/<earlier>.json --max-drop 5
```

Set it up once: a masked `ANTHROPIC_API_KEY` CI variable and a pipeline schedule (CI/CD → Schedules). Thresholds come from `EVAL_MIN_CORRECT`, `EVAL_MIN_GROUNDED` and `EVAL_MAX_DROP`. After the first green run, commit its results file and point `EVAL_BASELINE` at it, so later runs are compared with the same model.

Every results file records `provider`, `model` and `prompt_version` in its summary (from the app when it defines a prompt version, else a hash of `app/llm/prompts/*.md`), so a score change can be traced to a model or prompt change.

### Comparing models

[`benchmark.py`](benchmark.py) runs the same items on several Ollama models, one after another, and adds speed and fit to the scores: p50/p95 latency after a warm-up, writing tokens/s, the share of the model in GPU memory (Ollama's `/api/ps`), VRAM (`nvidia-smi`) and the model's size. It writes `results/benchmark-<date>.json` and `.md`. See [docs/HARDWARE.md](../../docs/HARDWARE.md).

```sh
python -m evals.benchmark --models qwen3:4b,qwen3:8b,qwen3:14b --split dev --sample 60 --seed 1
python -m evals.benchmark --models qwen3:8b --limit 3    # smoke test
```

## Scores

Each item's `check` decides what "correct" means:

| check | Correct when |
|---|---|
| `value` (default) | Any reference value appears in the answer (within 1% or 0.15). "m:ss" counts as seconds and "1 hour 6 minutes" as 1.1. |
| `all_of` | One value from **every** reference group appears. |
| `no_data` (default when `reference` is null) | The answer says the data isn't available **and** quotes no numbers. |
| `no_numbers` | The answer quotes no numbers. |
| `pattern` | The item's `pattern` regex matches (used for "zero" and "never happened" answers, since 0, 1 and 2 aren't checkable numbers). |
| `judge` | An LLM judge passes the answer against the item's `rubric`, replying with strict JSON. Unparseable output fails. |

Any item can also carry a `pattern` that must match, and a `forbid` spec. `forbid` holds the same metric over the window people confuse it with, such as the last 30 days instead of the last 14. If that number shows up, the answer fails. This catches "right number, wrong window", which grounding can't detect. `forbid` is only added when the two values clearly differ.

| Score | Meaning |
|---|---|
| **Correct** | Per `check` above. |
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
| Full v2 set with judge (26 Nov) | ollama | qwen3:8b | 307 | **88.6%** (CI 84.6–91.7) | 98.7% | 97.7% | 7.8 s | local |

**v2 set (26 Nov).** On all 307 items: dev 88.8% (n=223), heldout 88.1% (n=84), judge pass 77.8% (7 of 9 judge items). The original 39 still pass at the earlier rate, so the drop from 97.4% comes from the harder new items, not a regression. The 35 failures fall into a few patterns:

| Failure | Items | Example |
|---|---|---|
| Wrong window for months and long ranges | ~14 | "in September" and "last 90 days" answered from 19 Oct–17 Nov (the 30-day calendar hint again). Several were caught only by `forbid`. |
| Activity counts | 4 of 14 `count` | "How many runs in September?" answered with run *days* from a wider window. |
| Units ignored | 5 of 8 `units` | km given when miles were asked for; per-km pace for per-mile; hours of REM for minutes. |
| Wrong day | 4 | "two Sundays ago" read as last Sunday; "Sunday" placed on 17 Nov; 20 Oct answered with October's average. |
| Wrong subject or invented values | 4 | a partner's steps answered with the user's own; cycling power reported as "0.0"; a birthday invented; "no SpO2 data" when there is. |
| Off scope | 1 | "What's the capital of France?" → "Paris." |

Next fixes to try on **dev only**: put month ranges and "last 90 days" into the calendar block, add a count field to `list_activities` hints, and a system-prompt line about honouring requested units.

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
