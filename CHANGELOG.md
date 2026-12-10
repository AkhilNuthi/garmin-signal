# Changelog

All notable changes to Garmin Signal. Versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.10.0] - 2026-12-11

Ask Signal runs on any computer: a compact, fine-tuned model of about 300 MB replaces the 5 GB default, with no GPU needed, and gets more questions right.

### Added

- **Compact Ask engine:** the model writes only a JSON lookup plan, held to a schema by Ollama's constrained output. Code resolves the dates, runs the tools, writes the answer from templates and checks it. Tool output never goes back to the model. `ASK_ENGINE` or the `ask_engine` preference (`auto`, `compact`, `agent`); `auto` uses it for models of 1B parameters or fewer.
- **signal-ask 0.1:** Gemma 3 270M fully fine-tuned on 20,000 plans labelled by construction (`evals/trainset.py`; training and export in garmin-signal-ml). 96.4% correct and 98.8% grounded on the held-out evals (qwen3:8b: 84.7%), 306 MB loaded, 0.5 s per question on a CPU.
- **Model picker in Settings:** Compact, Large (`qwen3:8b`) or Custom, with a **Download** button that streams Ollama's progress. A preset that isn't published says how to build it instead.
- **Tiny model profile:** sized from Ollama's `/api/show`, so custom tags get the right context (2k), answer cap and batch size.
- **Benchmark memory budget:** `evals.benchmark --max-mb` fails a model whose loaded size is over budget, and `--engine` picks the engine. CI job `evals_compact` gates the compact model on CPU (85% correct, 98% grounded), automatic once `COMPACT_MODEL` names a published model.
- **Research library definitions** of HRV, resting heart rate and VO2 max, plus improving VO2 max, with citations.
- **Windows the code resolves:** dates without a year (the latest one), weekday names, "N days ago", "two Sundays ago", "last weekend", month names, date ranges, "this year" and "the N days before".

### Changed

- **Default local model is `signal-ask:0.1`** (was `qwen3:8b`, now the Large preset). In compact mode, general questions are answered only from the research library, and the weekly report uses its template.
- The bundled Ollama service sets `OLLAMA_NUM_PARALLEL=1` and `OLLAMA_MAX_LOADED_MODELS=1`.
- Research library search drops matches scoring under half the best one.

## [0.9.1] - 2026-12-10

### Changed

- **README rewritten** to be quick to read: install one-liners, run-from-source and test commands, screenshots, and a model-per-computer table. MCP, AI architecture and blog docs updated (24 tools, 314 eval items).

### Fixed

- **Follow-up suggestions no longer repeat a question already asked**, in this turn or earlier in the conversation, even when worded slightly differently ("…in the last 90 days?" after "…in the last 90 days, and how fast was it?").
- **Distance and duration summaries no longer read as per-workout figures:** `summarize_metric` for `run_km`, `distance_km`, `active_minutes` and `training_load` now says its mean/min/max are per calendar day (rest days count as 0) and adds `per_workout` mean/min/max, so Ask stops reporting "your shortest run was 0.0 km".

## [0.9.0] - 2026-12-10

Ask Signal becomes conversational and production-ready (injection defence, feedback, health panel, eval gate, a measured model benchmark), and the Explorer gets replay, targets, records and a period filter.

### Added

- **Prompt versioning:** every Ask answer, `ask_timings.jsonl` line and eval run records `prompt_version` (a short hash of the system prompt and tool schemas) and the model, so results can be traced to the exact prompt.
- **Ask Signal is conversational:** general questions ("what is HRV?", "how should I taper for a 10K?") are answered from general knowledge and labelled "General knowledge — not from your data" (`kind: "general"`, decided from the tools used, not by the model). Questions about your own numbers still must use tools: an answer that quotes numbers without looking anything up gets one nudge to fetch the data. Data answers keep strict grounding and the repair turn.
- **Follow-ups that work:** earlier answers carry the lookups they made, so "and the week before?" repeats the same lookup with new dates. Each answer offers 2–3 suggested follow-up questions as clickable chips (`follow_ups`, chosen without a model call).
- **Friendlier answers:** concise by default, longer when explaining, with markdown (bold, lists, inline code, links) rendered safely. "Who are you / what can you do" gets an instant overview of what Signal can do.
- **Answer feedback:** thumbs up / down (with an optional comment) on every Ask answer, saved with its question, answer, model and prompt version to `logs/ask_feedback.jsonl` (`POST /api/ask/feedback`). Every answer and timings line now has an `answer_id`. `scripts/feedback_to_evals.py` turns thumbs-down answers into draft eval items for review.
- **Adversarial evals:** `evals/adversarial.jsonl` plants prompt injections in journal notes, tags and a workout name for one question at a time (`python -m evals.run --adversarial`).
- **AI health** in Settings (`GET /api/ai/health`): questions, p50/p95 latency, verified and repair rates, writing speed (tokens/s) and thumbs up/down over 7, 30 or 90 days, by model and by prompt version, with the latest thumbs-down questions. Computed from Ask Signal's local logs.
- **Ask learns from your ratings:** a thumbs up on a verified data answer stores the lookups behind it (never the answer or its numbers) as an example keyed by a time-slotted signature, so "steps last week" and "steps in October" are one lesson. Switched on, similar questions get up to two examples in the question message (the cached system prompt is unchanged). A thumbs down with a comment offers **Try again with this hint**, and a thumbs up on the retry stores the corrected lookups. Settings → **Learned examples** (below AI assistants) lists, deletes and forgets them and has the on/off toggle (`ask_memory_enabled`, `ASK_MEMORY`); `GET`/`DELETE /api/ask/memory`. Off by default: on a 60-item held-out eval it scored 91.5% vs 88.1% correct, within noise, at +0.26 s p50 (see "Learning from feedback" in `docs/AI_ARCHITECTURE.md`).
- **AI health** shows how many answers used a learned example and the thumbs-up rate with and without one.
- **`evals/run.py --memory-from <results.json>`** seeds learned examples from an earlier run's correct dev items to measure their effect.
- **Free GPU memory now** in Settings → AI assistants while the local model is loaded (`POST /api/llm/unload`); the next question reloads it. The Ask page header shows the model and how much memory it holds ("Local · qwen3:8b · 6.0 GB loaded" or "Ask is off"), linking to these settings.
- **GPU share of the local model** in Settings → AI assistants ("100% GPU"), from Ollama's `/api/ps`, with a hint when part of it runs on the CPU.
- **Model profiles:** context size, answer cap and timeout follow the model's size, so `qwen3:4b` and `qwen3:14b` work out of the box. `OLLAMA_NUM_CTX`, `OLLAMA_NUM_PREDICT` and the new `OLLAMA_TIMEOUT_S` still override them.
- **Eval gate:** `python -m evals.gate` fails when accuracy or grounding falls below a threshold or drops against a baseline (compared on shared items). A scheduled or manual `evals_gate` CI job runs it on a 30-item Claude Haiku sample.
- **Offline eval test in CI:** a scripted provider answers golden items through the real agent loop, tools and grounding, with no model.
- **Model benchmark:** `python -m evals.benchmark --models qwen3:4b,qwen3:8b,...` runs the evals on each local model and reports accuracy, grounding, p50/p95 latency, tokens/s, GPU share and VRAM as JSON and Markdown.
- **docs/HARDWARE.md:** which local model to run on which computer (CPU only, 8 GB NVIDIA, Apple Silicon, 12–16 GB VRAM, or Claude), with the KV-cache memory arithmetic.
- **Production readiness checklist** in `docs/AI_ARCHITECTURE.md`: grounding, evals, CI gate, versioning, observability, feedback, guards, privacy, cost and MCP security, each with where it lives in the code.
- **Unlock replay** on the Explorer map: play or scrub through time and watch tiles unlock by first-visit date, with the date and a running tile count. Steps instead of animating under *prefers-reduced-motion*. Heatmap lines now carry their `date`; `/api/explorer/tiles` adds `hidden_dates`.
- **Explorer targets:** the exact tiles that would grow your max square to N+1 and the five nearest unexplored tiles (from your home city, or the middle of your cluster), with straight-line distance and direction. Shown as an orange map layer and a "Where to explore next" card; picking one zooms the map to it. Never inside a privacy zone.
- **Records on the Explorer map:** fastest 5 km+ pace, longest run, most climbing and the longest walk, ride or hike, as a list that draws the route (`GET /api/explorer/records`).
- **Year and month filter** on Explorer: the map, tiles, records and headline numbers for one period (`since`/`until` on `/api/explorer/tiles`, `/api/explorer/heatmap` and `/api/explorer/records`). The static demo records every period.

### Changed

- **The local model is freed sooner:** Ollama now keeps it loaded for 10 idle minutes instead of 30 (`OLLAMA_KEEP_ALIVE` still overrides). The first question after a longer pause waits a few seconds while it reloads.
- Clearer setup messages when Ollama isn't running or the model isn't downloaded, with the exact command to run.
- The bundled `ollama` Compose service runs with flash attention and a q8_0 KV cache. The README explains how to set both on your own Ollama.

### Security

- **Prompt-injection defence for Ask Signal:** tool results are fenced as data (`<tool_data>`), the system prompt says text inside is never an instruction, notes, tags and names containing instruction-like text are removed, and numbers typed into them never count as evidence, before the model or the grounding check sees them.

### Fixed

- **qwen3:4b answers questions again:** with thinking off it wrote its reasoning into the answer and never called a tool (49% correct on held-out evals). Small models now run with Ollama's thinking mode on (`OLLAMA_THINK` overrides): 90% correct, at ~27 s per answer.
- **Ratings survive a restart:** an answer that is no longer in memory is found in `ask_timings.jsonl` (which now logs each answer's lookups, kind and memory hits), instead of "too old to rate".
- **Turning Ask off frees the GPU:** switching Settings → AI assistants to Off or Claude, or choosing another local model, unloads the previous model from Ollama right away instead of holding ~6 GB of VRAM until `keep_alive` expires. Warm-up and weekly reports load nothing while Ask is off.
- **Privacy zones now hide tiles too:** Explorer tiles that touch a zone are no longer drawn or returned by `/api/explorer/tiles` (a new `hidden` count says how many). Totals still include them. The Privacy zones card explains what a zone does.

## [0.8.0] - 2026-11-29

AI features that stay on your computer by default, plus weather context.

### Added

- **Eval harness v2:** 307 questions (39 golden, 68 edge cases, 200 generated) with computed reference answers, a hashed dev/heldout split, `forbid` checks, repeats, an optional LLM judge and baseline diffs. First full run: 88.6% correct, 98.7% grounded.
- **Named date windows and a unit conversion tool** for the agent.
- **Static demo** of the synthetic athlete, published to GitLab Pages from `main`.
- MIT license, security policy and bug report template.

- **Answers appear as they're written** on the Ask page (`POST /api/ask/stream`, Server-Sent Events), with "Looking up …" while tools run. The verified badge appears once every number is checked; if a number fails the check, the corrected answer replaces the streamed one.

- **Bedtime and wake time** from Garmin's sleep data, as `bedtime` and `wake_time` metrics (answered as clock times) and on each day.
- **Ask timings:** every question logs where its time went to `backend/logs/ask_timings.jsonl`; `scripts/ask_timings.py` analyses it.

- **More for assistants to work with:** 6 new tools (`metric_by_period`, `top_days`, `top_activities`, `correlate`, `get_activity`, `get_race_results`), about 20 more metrics (sleep stages, SpO₂, breathing rate, VO₂ max, Body Battery low and charged, intensity minutes, calories burned, floors, pace, workout HR) and a `sport` filter on the metric tools. Ask Signal evals grew to 39 questions: 97.4% correct, 100% grounded on qwen3:8b.
- **Shared read-only tool layer** (`backend/app/agent/tools.py`): 22 tools over demo or live data, used by everything below. Arithmetic tools (`summarize_metric`, `compare_periods`, `tag_effect`) do the maths so models don't.
- **MCP server:**
  - `/mcp/` serves your data behind a rotatable agent token.
  - `/mcp-demo/` serves the demo athlete openly.
  - Settings → AI assistants copies ready-made Claude Code and Claude Desktop commands.
- **Ask Signal** (`/ask`, `POST /api/ask`):
  - Plain-English questions answered by a tool-calling model.
  - Every number is checked against tool output (grounding), with one repair turn and a "Numbers verified" badge.
  - Local **Ollama** by default (`qwen3:8b`). **Claude** is opt-in, with a privacy banner.
- **Weekly report:**
  - Written after Monday's sync from deterministic facts, grounded against them.
  - Falls back to a template; shown on Today (`/api/reports/weekly`).
- **Weather context** (opt-in):
  - Hourly home-city weather from Open-Meteo, synced as a new stream.
  - Heat-adjusted pace and personal heat sensitivity (95% bootstrap interval) on Training, with a weather chip on activities.
  - Methodology in `docs/methodology/weather.md`.
- **Evals:** 31 golden questions on the demo athlete with computed references, plus `python -m evals.run` and a manual CI job.
- **Demo-only mode:** `SIGNAL_DEMO_ONLY=1` makes a read-only public showcase that never uses Claude.
- **Compose:** an optional bundled `ollama` service (`--profile local-ai`). By default the app reaches an Ollama on the host.

### Changed
- **Schema v8:** new `weather_hourly` and `weekly_reports` tables.
- **New preferences:** `weather_enabled`, `llm_provider`, `ollama_model`, `anthropic_model`.
- **New dependencies:** `mcp` and `anthropic`.

### Explorer (in progress)
- **GPS tracks:** sync downloads each outdoor activity's route (up to 20 per sync, newest first), cleans spikes and gaps, simplifies to 5 m and stores it locally (schema v9). Settings → GPS routes switches it off.
- **Explorer API:** zoom-14 tiles visited, max square, cluster, next-square gap, milestone ETA, route heatmap, single tracks and privacy zones (`/api/explorer*`, `/api/activities/{id}/track`). Methodology: `docs/methodology/explorer.md`.
- **Explorer badges:** Pathfinder, Cartographer, Square one, Ten by ten, New ground, Home turf.
- **ML export:** new counts-only `explorer` dataset.
- **Explorer page** (`/explorer`): MapLibre map, downloaded only on this page, on a plain offline background by default. Glowing route heatmap with a sport filter, visited tiles (cluster brighter, tiles new this week pulse unless reduced motion is on), max square with its N×N label and the next-square gap. Optional Streets (OpenFreeMap, remembered per browser). Also new tiles per week, new-ground list, milestone ETA and privacy zones placed by clicking the map.
- **Route sketches** on activity cards with a `+N tiles` pill that opens the route on the Explorer map, and a one-time "+N new tiles" toast on Today.

### Fixed
- `/api/v1/journey` no longer sends the home city's coordinates to the ML worker.

## [0.7.0] - 2026-11-20

Signal is now ready for Garmin owners who aren't developers: one-line install, setup in the browser, and no files to edit.

### Added
- **One-line installers** for Windows (PowerShell) and macOS/Linux (`install/`). They check Docker, pick a free port, start Signal and open it. Re-running one upgrades Signal and keeps your data; the uninstallers keep data unless asked.
- **First-run setup** (`/welcome`):
  - Connect Garmin by pasting a Personal API key, which is checked with Garmin before it's saved.
  - Set your timezone, daily sync time and watch start date.
  - The first two-year sync runs in the background with a progress bar (`POST /api/sync/start`, `GET /api/sync/progress`).
- **Settings:**
  - Replace or disconnect the Garmin key, and edit the sync schedule and timezone. Values set by environment variables show as locked.
  - An optional **password**, with a lock screen and login backoff. `SIGNAL_RESET_PASSWORD=1` recovers a forgotten one.
  - **Backup & restore.** Downloads never contain secrets. Restore validates the file, keeps a safety copy and keeps you connected.
- **Update check** against the project's GitLab tags, with a dismissible banner. It can be turned off in Settings or with `SIGNAL_UPDATE_CHECK=off`.
- **Forecasts with no setup:**
  - The ML worker runs by default and idles until **Forecasts (beta)** is switched on in Settings.
  - The app generates the worker token and shares it through a small `garmin-shared` volume, so the worker never sees the database.
  - New token-protected endpoints: `GET /api/v1/ml/config` and `GET /api/v1/journey`.

### Changed
- **Secrets storage:** the Garmin key, password hash and tokens live in a new `secrets` table (schema v6), separate from preferences.
- **Daily scheduler:** it now always runs, skips while no key is set, and re-plans when settings change.
- **`/api/v1/export/*`** now requires the worker token.
- **Compose:** `build: .` moved to `docker-compose.override.yml`, so `docker-compose.yml` works on its own.
- **Docs:** the README is written for Garmin owners; developer docs moved to `docs/DEVELOPMENT.md`.

## [0.6.0] - 2026-11-20

### Added
- **Forecasts from Signal ML** (the new `garmin-signal-ml` service):
  - **Recovery page:** a "Tomorrow morning" card with HRV and resting-HR forecasts and 80% ranges. It labels honestly whether a model or a simple baseline produced them; rest, typical and hard scenarios appear only once a model beats the baseline. It also shows the illness/overreaching signal.
  - **Expedition:** the model's 80% ETA range for the next milestone.
- **`docker-compose.yml` profiles:** `ml` runs the forecasting worker; `mlflow` adds the MLflow UI on port 5000.

## [0.5.0] - 2026-11-20

### Added
- **Automatic daily sync** while the app runs, at `SYNC_DAILY_AT` (default 06:00 local time; `off` disables it).
- **`GET /api/v1/export/{daily,activities,steps}`**: a versioned, read-only export for the ML service, with no raw payloads and no GPS.
- **Predictions inbox** (`/api/v1/predictions`, schema v5): token-protected (`ML_INGEST_TOKEN`) storage for forecasts with intervals, nominal coverage and backtest skill.

### Fixed
- Validation errors no longer turn into a 500 when a request contains NaN or Infinity.

## [0.4.0] - 2026-11-20

### Added
- **Home city.** A one-time OpenStreetMap lookup in Settings stores your city, state and country boundaries locally (schema v4). Their perimeters become Expedition milestones, and the fun facts become local, for example "Around Bengaluru 4.7×".
- **Landmarks from home.** "As far as…" names real cities from Natural Earth at great-circle distances from home, such as Bengaluru → Chennai or Bengaluru → Mumbai. In each distance band, the most prominent city on the map is chosen, not just the biggest.
- **City suggestions.** The Settings city field suggests places as you type: every Indian town of 15,000+ people and larger cities worldwide (GeoNames, bundled, offline).
- **Interactive globe.** A d3-geo orthographic Earth with real coastlines and your home outlines:
  - Your walk is drawn as a great circle from home.
  - The far side is hidden behind the horizon, and the camera flies along your route to the walker.
  - Drag with inertia, use the arrow keys, or double-click to return. The night side is shaded.
  - Reduced-motion settings are respected.

### Changed
- The home milestone track uses evenly spaced stations (Home → city → state → country → Earth) that fill segment by segment, so labels never overlap.

### Fixed
- The progress line no longer draws across the front of the globe past 50%, and laps beyond the first are shown.
- On narrow screens, the hero's rocket icon was scaled up by the globe's mobile style.

## [0.3.0] - 2026-11-19

### Added
- `docs/methodology/`: one page per derived metric covering the formula, inputs, sources, assumptions, limitations and the tests that pin it, plus `references.bib`.
- A `methodology` block on every derived metric in the API (id, version, evidence grade, summary, references), shown in a new **Method** chip on the Today, Recovery, Training and Expedition cards.
- Golden tests that reproduce published worked examples: Riegel, the Daniels VDOT tables, Edwards and Banister TRIMP, the Williams EWMA, and the Banister steady state.
- Banister fitness, fatigue and form on the load card.
- VO₂max cross-check for the 10K forecast using the Daniels–Gilbert equations.

### Changed
- **Readiness v2.** HRV is now the 7-day ln(rMSSD) mean against your prior 60-day mean ± ½ SD (Plews 2013, Buchheit 2014). Resting HR now uses your own SD, not a fixed 7 bpm ramp. Sleep duration against sleep need is a new component. On the author's data, scores moved by −13 to +20 points, mostly because sleep duration below Garmin's sleep need now counts.
- **Training load fallback.** Edwards or Banister TRIMP, using your real resting HR and observed max HR, replaces the duration × (HR − 60) proxy.
- **ACWR** now uses exponentially weighted averages (Williams 2017) instead of rolling sums.
- **10K forecast.** A personal Riegel exponent is fitted once results exist at two or more distances. With 3 or more results, the range is a leave-one-out backtest.
- **Week-over-week changes** are reported only when they exceed ½ SD of your own history.
- Earth's circumference is now WGS 84 (40,075,017 m) and Everest is 8,848.86 m (2020 survey).

## [0.2.2] - 2026-11-18

### Fixed
- Image publishing in CI: `buildx` now uses a named Docker context, which Docker-in-Docker requires.

### Changed
- Multi-architecture builds compile the web app once, natively, instead of again under ARM emulation; a full two-architecture build now takes about a minute locally.

## [0.2.1] - 2026-11-18

### Added
- Published Docker image for `linux/amd64` and `linux/arm64` in the GitLab Container Registry, built by CI on every version tag.
- Docker quick start in the README: run with only `docker-compose.yml` and a `.env` file.
- `CHANGELOG.md`.

### Changed
- The container runs as a non-root user, has a health check and labels its version.
- Port (`SIGNAL_PORT`) and image version (`SIGNAL_VERSION`) are configurable in compose; logs are written to the data volume.

## [0.2.0] - 2026-11-18

### Added
- Pages: Today, Journal (calendar, day entries, year heatmap), Training, Recovery, Expedition (50M-step walk around the Earth with milestones and badges) and Settings.
- Light, dark and system themes, and a mobile tab bar.
- Versioned database migrations with automatic backups; incremental per-stream Garmin sync; lifetime step backfill; VO₂ max sync.
- Backend tests that never touch real data; frontend lint and tests; CI runs all checks.

### Fixed
- Sleep score, resting HR and stress were always empty because Garmin nests these fields.
- Nightly HRV no longer falls back to the weekly average.
- Sunday activities were missing from weekly charts in timezones ahead of UTC.

### Security
- Owner names and profile IDs are removed from stored Garmin payloads.

## [0.1.0]

- First multisport dashboard with demo mode, Garmin Personal API sync and a 10K projection.
