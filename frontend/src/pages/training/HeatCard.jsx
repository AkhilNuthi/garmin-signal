import { Link } from 'react-router-dom'
import { CloudSun } from 'lucide-react'
import { useWeather } from '../../api/hooks.js'
import { ScatterChart } from '../../components/charts/ScatterChart.jsx'
import { Card, CardHeader, EmptyState, ErrorState, MethodChip, Pill, Skeleton } from '../../components/ui/index.jsx'
import { formatDate, formatPace } from '../../lib/format.js'
import page from '../page.module.css'

function SensitivityLine({ s }) {
  if (s.status === 'estimated') {
    const slower = s.effect_pct_per_5c < 0
    return (
      <p>
        Each <b>+5 °C</b> of dew point changes your running efficiency by <b>{s.effect_pct_per_5c}%</b>
        {' '}<span className={page.muted}>(95% interval {s.ci95[0]}% to {s.ci95[1]}%, {s.n} runs)</span>.
        {slower ? ' Humid days cost you more effort for the same pace.' : ''}
      </p>
    )
  }
  return <p className={page.small}>Not enough evidence for a personal heat effect yet: {s.reason}</p>
}

/** Heat and humidity: personal sensitivity, efficiency vs dew point and heat-adjusted pace of recent runs. */
export function HeatCard({ days }) {
  const query = useWeather(Math.max(days, 30))
  return (
    <Card>
      <CardHeader kicker="Weather context" title="Heat & humidity" actions={query.data && <MethodChip method={query.data.sensitivity.methodology} />} />
      {query.isPending ? <Skeleton height={220} /> : query.isError ? <ErrorState error={query.error} onRetry={query.refetch} /> : <HeatContent data={query.data} />}
    </Card>
  )
}

function HeatContent({ data }) {
  if (!data.enabled || !data.has_home) {
    return (
      <EmptyState icon={CloudSun} title="Weather context is off" action={<Link to="/settings#weather">Turn it on in Settings</Link>}>
        Signal can add home-city heat and humidity to outdoor workouts and learn how much heat slows you down.
      </EmptyState>
    )
  }
  const runs = data.activities.filter(a => a.sport === 'Run' && a.conditions && a.pace_s_per_km).slice(0, 4)
  if (!data.points.length) return <EmptyState icon={CloudSun} title="No weather yet">It arrives with the next sync.</EmptyState>
  return (
    <div className={page.stackLg}>
      <SensitivityLine s={data.sensitivity} />
      <ScatterChart ariaLabel="Running efficiency against dew point" xLabel="dew point °C" yLabel="efficiency (m/min per beat)"
        points={data.points.map(p => ({ x: p.dew_point_c, y: p.ef, label: `${formatDate(p.date)} · dew ${p.dew_point_c} °C · EF ${p.ef.toFixed(2)}` }))} />
      {runs.length > 0 && (
        <ul className={page.list}>
          {runs.map(r => (
            <li key={r.activity_id}>
              <span style={{ flex: 1 }}>{formatDate(r.start_date)} · {Math.round(r.conditions.temp_c)} °C, dew {Math.round(r.conditions.dew_point_c)} °C</span>
              <span className={page.muted}>{formatPace(r.pace_s_per_km)}</span>
              {r.heat_penalty_pct >= 0.5 && <Pill title="Equivalent pace in cool conditions">≈ {formatPace(r.adjusted_pace_s_per_km)} cool</Pill>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
