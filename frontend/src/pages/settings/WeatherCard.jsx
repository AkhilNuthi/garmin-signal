import { CloudSun } from 'lucide-react'
import { useLiveHome, useSavePreferences } from '../../api/hooks.js'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { Card, CardHeader, Pill } from '../../components/ui/index.jsx'
import page from '../page.module.css'

/** Opt-in weather context: hourly weather at the home city from Open-Meteo, for heat-adjusted pace. */
export function WeatherCard({ settings }) {
  const save = useSavePreferences()
  const home = useLiveHome()
  const { notify } = useToast()
  const enabled = Boolean(settings.weather_enabled)
  const hasHome = Boolean(home.data)
  const toggle = event => save.mutate({ weather_enabled: event.target.checked }, {
    onSuccess: r => notify(r.weather_enabled ? 'Weather on. It arrives with the next sync.' : 'Weather off'),
    onError: e => notify(e.message, 'error'),
  })
  return (
    <Card id="weather">
      <CardHeader kicker="Context" title="Weather" actions={<CloudSun size={16} />} />
      <div className={page.stackLg}>
        <label className={page.row}>
          <input type="checkbox" checked={enabled} onChange={toggle} disabled={save.isPending} />
          <span>Add heat and humidity to outdoor workouts</span>
        </label>
        <p className={page.small}>
          Signal fetches hourly weather for your home city from Open-Meteo. Only the city's location, rounded to about 1 km, is sent;
          workout GPS never is. It powers heat-adjusted pace and your personal heat sensitivity on the Training page.
        </p>
        {enabled && !hasHome && <div className={page.row}><Pill dot="var(--status-warning)">Set a home city above to start</Pill></div>}
      </div>
    </Card>
  )
}
