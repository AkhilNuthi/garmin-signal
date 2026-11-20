import { Sparkles } from 'lucide-react'
import { useSavePreferences } from '../../api/hooks.js'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { Card, CardHeader, Pill } from '../../components/ui/index.jsx'
import { forecastsStatus } from '../../lib/predictions.js'
import page from '../page.module.css'

const STATUS_DOT = { off: 'var(--muted)', waiting: 'var(--status-warning)', quiet: 'var(--status-warning)', ok: 'var(--status-good)' }

/** Turns the optional ML forecasting service on or off; it polls this setting. */
export function ForecastsCard({ settings }) {
  const save = useSavePreferences()
  const { notify } = useToast()
  const { enabled } = settings.forecasts
  const status = forecastsStatus(settings.forecasts)
  const toggle = event => save.mutate({ forecasts_enabled: event.target.checked }, {
    onSuccess: r => notify(r.forecasts.enabled ? 'Forecasts turned on' : 'Forecasts turned off'),
    onError: e => notify(e.message, 'error'),
  })
  return (
    <Card id="forecasts">
      <CardHeader kicker="Signal ML" title="Forecasts (beta)" actions={<Sparkles size={16} />} />
      <div className={page.stackLg}>
        <label className={page.row}>
          <input type="checkbox" checked={enabled} onChange={toggle} disabled={save.isPending} />
          <span>Show forecasts for tomorrow's recovery and your next milestone</span>
        </label>
        <p className={page.small}>
          Signal trains small models on this computer from your own history. Nothing leaves the computer. It needs a few months
          of data, and it only shows a forecast when that forecast beats simple guesses like "same as today" in tests on your past data.
        </p>
        <div className={page.row}><Pill dot={STATUS_DOT[status.state]}>{status.label}</Pill></div>
      </div>
    </Card>
  )
}
