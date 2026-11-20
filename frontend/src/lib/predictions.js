// Reading forecasts posted by the garmin-signal-ml service (see /api/v1/predictions).

const BASELINES = { persistence: 'same as today', mean7: 'your 7-day average', weekday_mean: 'your weekday average' }
const MODELS = { ridge: 'ridge regression', holt_winters: 'Holt–Winters' }

/** What produced a forecast, from model_version "name@trained-through". */
export function servedBy(modelVersion) {
  const name = String(modelVersion ?? '').split('@')[0]
  return { name, isBaseline: name in BASELINES, label: BASELINES[name] ?? MODELS[name] ?? name }
}

/** The newest forecast per target among rows matching `model`. */
export function latestByTarget(items, model) {
  const out = {}
  for (const row of items ?? []) {
    if (row.model !== model) continue
    const current = out[row.target]
    if (!current || row.target_date > current.target_date) out[row.target] = row
  }
  return out
}

/** Backtest error reduction vs "same as yesterday", from MASE (null when not better). */
export function skillPercent(mase) {
  return mase != null && mase < 1 ? Math.round((1 - mase) * 100) : null
}

// Same thresholds as the illness_signal model card (robust z-score convention).
export function illnessLevel(score) {
  if (score == null) return null
  return score >= 2.5 ? 'alert' : score >= 1.5 ? 'watch' : 'normal'
}

/** ISO date `days` after `iso`. */
export function addDays(iso, days) {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + Math.round(days))
  return d.toISOString().slice(0, 10)
}

const QUIET_AFTER_MS = 36 * 3600 * 1000

/** One status line for the Settings toggle, from settings.forecasts ({ enabled, last_prediction_at }). */
export function forecastsStatus(forecasts, now = Date.now()) {
  if (!forecasts?.enabled) return { state: 'off', label: 'Off' }
  const last = forecasts.last_prediction_at ? new Date(forecasts.last_prediction_at).getTime() : null
  if (last == null) return { state: 'waiting', label: "On · the forecasting service hasn't reported yet" }
  const hours = Math.round((now - last) / 3600_000)
  if (now - last > QUIET_AFTER_MS) return { state: 'quiet', label: `On · no new forecast for ${Math.round(hours / 24)} days; is the garmin-signal-ml container running?` }
  return { state: 'ok', label: hours < 1 ? 'On · last forecast just now' : `On · last forecast ${hours}h ago` }
}
