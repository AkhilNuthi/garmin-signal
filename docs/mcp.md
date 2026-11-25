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

| Tool | What it returns |
|---|---|
| `get_today` | Readiness and its parts, last night's sleep, Body Battery, steps, intensity minutes, streaks, latest activity |
| `get_recovery` | HRV against its normal band, sleep stages, resting HR against baseline, stress, Body Battery (last N days) |
| `get_training` | Weekly volume by sport, acute/chronic load, HR zones, VO₂ max, records, 10K forecast |
| `list_activities` | Workouts between two dates |
| `get_day` | Everything about one day |
| `get_journal_entries` | Mood, energy, tags and notes between two dates |
| `get_daily_series` | One value per day for a metric |
| `summarize_metric` | n, mean, median, min, max, sd of a metric over a window |
| `compare_periods` | Two windows side by side, with difference and % change |
| `tag_effect` | A metric on days after a journal tag vs other days (association only) |
| `get_journey` | Lifetime steps as a walk around the Earth |
| `get_achievements` | Streaks and badges |
| `get_activity_weather` | Heat, humidity and heat-adjusted pace for outdoor workouts (when weather is on) |
| `get_heat_sensitivity` | Your personal heat effect, with a 95% interval |
| `get_weekly_report` | A Monday-to-Sunday report: facts plus the written summary |
| `get_forecasts` | Signal ML forecasts, when switched on |

Metrics for the series tools: `hrv_ms`, `resting_hr`, `sleep_score`, `sleep_hours`, `body_battery`, `stress`, `steps`, `training_load`, `active_minutes`, `mood`, `energy`.

## Behind a reverse proxy

MCP checks the `Host` header to block DNS-rebinding attacks and accepts only localhost by default. Add other hostnames with `SIGNAL_ALLOWED_HOSTS=signal.example.com` in `.env`.
