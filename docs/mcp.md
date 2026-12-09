# Use your Signal data from AI assistants (MCP)

Signal is an [MCP](https://modelcontextprotocol.io) server. Claude Code, Claude Desktop or any other MCP client can read your sleep, recovery, training, steps and journal through it, and answer questions with your real numbers.

- **Read-only.** No tool can change anything.
- **Private by default.** `/mcp/` needs your agent token. Only the synthetic demo athlete at `/mcp-demo/` is open.
- **Your assistant decides where data goes next.** Signal sends data only to the client you connect. What that client does with it (for example, sending it to a cloud model) is up to the client, so only connect assistants you trust.

## Connect

Open **Settings → AI assistants** in Signal. The card shows your token and copies ready-made commands.

**Claude Code**

```sh
claude mcp add --transport http signal http://localhost:8000/mcp/ --header "Authorization: Bearer <token>"
```

**Claude Desktop** (via the `mcp-remote` bridge, in `claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "signal": {
      "command": "npx",
      "args": ["mcp-remote", "http://localhost:8000/mcp/", "--header", "Authorization: Bearer <token>"]
    }
  }
}
```

**Try it without your data:**

```sh
claude mcp add --transport http signal-demo http://localhost:8000/mcp-demo/
```

Then ask something like *"Using Signal, how did my sleep last week compare with the week before?"*

Keep the trailing slash in the URL (`/mcp/`). Use **Rotate** in Settings if the token leaks; old clients stop working at once.

## Tools

The same 24 read-only tools that power Ask Signal. None of them returns GPS coordinates.

| Tool | What it returns |
|---|---|
| `get_today` | Readiness and its parts, last night's sleep, Body Battery, steps, intensity minutes, streaks, latest activity |
| `get_recovery` | HRV against its normal band, sleep stages, resting HR against baseline, stress, Body Battery (last N days) |
| `get_training` | Weekly volume by sport, acute/chronic load, HR zones, VO₂ max, records, 10K forecast |
| `list_activities` | Workouts between two dates |
| `get_day` | Everything about one day |
| `get_journal_entries` | Mood, energy, tags and notes between two dates |
| `get_daily_series` | One value per day for a metric |
| `summarize_metric` | n, mean, median, min, max, sd of a metric over a window; for workout distance, time and load also per-workout mean, min and max |
| `metric_by_period` | A metric totalled and averaged per week or month |
| `top_days` | Best or worst N days for a metric |
| `top_activities` | Longest, fastest, hardest N workouts |
| `correlate` | Correlation between two daily metrics, with an optional lag (association only) |
| `get_activity` | One workout in full: numbers, RPE and note, weather |
| `get_race_results` | Logged races and time trials, best time per distance |
| `compare_periods` | Two windows side by side, with difference and % change |
| `tag_effect` | A metric on days after a journal tag vs other days (association only) |
| `get_journey` | Lifetime steps as a walk around the Earth |
| `get_achievements` | Streaks and badges |
| `get_activity_weather` | Heat, humidity and heat-adjusted pace for outdoor workouts (when weather is on) |
| `get_heat_sensitivity` | Your personal heat effect, with a 95% interval |
| `get_weekly_report` | A Monday-to-Sunday report: facts plus the written summary |
| `get_forecasts` | Signal ML forecasts, when switched on |
| `lookup_science` | Entries from Signal's vetted research library, with citation and evidence strength |
| `convert` | Unit conversion (km/mi, pace per km/mile, minutes/hours, kg/lb), so a model never converts by itself |

Metrics for the series tools (`get_daily_series`, `summarize_metric`, `compare_periods`, `metric_by_period`, `top_days`, `correlate`, `tag_effect`):

- **Wellness:** `hrv_ms`, `hrv_weekly_avg`, `resting_hr`, `sleep_score`, `sleep_hours`, `deep_sleep_hours`, `rem_sleep_hours`, `light_sleep_hours`, `awake_hours`, `sleep_need_hours`, `body_battery`, `body_battery_low`, `body_battery_charged`, `body_battery_drained`, `stress`, `spo2`, `respiration`, `vo2max`, `intensity_minutes`, `calories_burned`, `active_calories_burned`, `floors`, `steps`, `step_km`.
- **Workouts** (optional `sport` filter): `training_load`, `active_minutes`, `activity_count`, `distance_km`, `run_km`, `activity_avg_hr`, `pace_s_per_km`.
- **Journal:** `mood`, `energy`.

## Behind a reverse proxy

MCP checks the `Host` header to block DNS-rebinding attacks and accepts only localhost by default. Add other hostnames with `SIGNAL_ALLOWED_HOSTS=signal.example.com` in `.env`.
