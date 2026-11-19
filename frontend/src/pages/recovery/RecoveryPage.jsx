import { useState } from 'react'
import { HeartPulse, Info, Moon, Wind } from 'lucide-react'
import { useRecovery } from '../../api/hooks.js'
import { LineChart } from '../../components/charts/LineChart.jsx'
import { RangeBars } from '../../components/charts/RangeBars.jsx'
import { StackedBars } from '../../components/charts/StackedBars.jsx'
import { Legend } from '../../components/charts/Tooltip.jsx'
import { READINESS_TONE, SLEEP_STAGES } from '../../components/readiness.js'
import { Card, CardHeader, EmptyState, ErrorState, InfoTip, MethodChip, Pill, ProgressBar, Ring, Segmented, Skeleton } from '../../components/ui/index.jsx'
import { formatDate, formatNumber, humanizeLabel } from '../../lib/format.js'
import page from '../page.module.css'
import { TomorrowCard } from './TomorrowCard.jsx'
import styles from './recovery.module.css'

const PERIODS = [[14, '2 weeks'], [30, '30 days'], [90, '90 days']]

export default function RecoveryPage() {
  const [days, setDays] = useState(30)
  const query = useRecovery(days)
  return (
    <div className={`${page.page} ${styles.zone}`} data-zone="recovery">
      <header className={page.header}>
        <div>
          <div className={page.eyebrow}>Recovery</div>
          <h2 className={page.title}>How you're absorbing training.</h2>
          <p className={page.subtitle}>Sleep, HRV, resting heart rate and Body Battery — trends, not verdicts.</p>
        </div>
        <Segmented label="Period" value={days} onChange={setDays} options={PERIODS} />
      </header>
      {query.isPending ? <Skeleton height={640} /> : query.isError ? <ErrorState error={query.error} onRetry={query.refetch} /> : <RecoveryContent data={query.data} />}
    </div>
  )
}

function RecoveryContent({ data }) {
  const a = data.averages
  return (
    <>
      <div className={page.wideRight}>
        <ReadinessExplainer readiness={data.readiness.current} weights={data.weights} />
        <Card>
          <CardHeader kicker="Signal readiness" title="Readiness over time" />
          {data.readiness.series.length > 1 ? (
            <LineChart dates={data.readiness.series.map(p => p.date)} yDomain={[0, 100]} ariaLabel="Readiness score trend"
              series={[{ key: 'r', label: 'Readiness', color: 'var(--series-3)', values: data.readiness.series.map(p => p.score), dots: data.readiness.series.length <= 31 }]} />
          ) : <EmptyState icon={HeartPulse} title="Not enough data yet" />}
        </Card>
      </div>
      <TomorrowCard />
      <div className={page.grid4}>
        <Small label="Avg HRV" value={a.hrv_ms != null ? `${Math.round(a.hrv_ms)} ms` : '—'} />
        <Small label="Avg sleep" value={a.sleep_hours != null ? `${a.sleep_hours.toFixed(1)} h` : '—'} hint={a.sleep_score != null ? `score ${Math.round(a.sleep_score)}` : null} />
        <Small label="Avg resting HR" value={a.resting_hr != null ? `${Math.round(a.resting_hr)} bpm` : '—'} />
        <Small label="Breathing · SpO₂" value={a.respiration != null ? `${a.respiration.toFixed(1)} brpm` : '—'} hint={a.spo2 != null ? `SpO₂ ${Math.round(a.spo2)}%` : null} />
      </div>
      <div className={page.grid2}>
        <HrvCard hrv={data.hrv} />
        <SleepCard sleep={data.sleep} />
      </div>
      <div className={page.grid3}>
        <RhrCard rows={data.resting_hr} />
        <Card>
          <CardHeader kicker="Energy" title="Body Battery range" actions={<InfoTip>Each bar runs from the day's lowest to highest Body Battery.</InfoTip>} />
          {data.body_battery.length ? (
            <RangeBars data={data.body_battery} color="var(--series-3)" ariaLabel="Daily Body Battery low to high" />
          ) : <EmptyState title="No Body Battery data" />}
        </Card>
        <Card>
          <CardHeader kicker="Load on the nervous system" title="All-day stress" />
          {data.stress.length > 1 ? (
            <LineChart height={200} dates={data.stress.map(s => s.date)} yDomain={[0, 60]} ariaLabel="Average daily stress"
              series={[{ key: 's', label: 'Avg stress', color: 'var(--series-2)', values: data.stress.map(s => s.avg) }]} />
          ) : <EmptyState title="No stress data" />}
        </Card>
      </div>
      <p className={page.note}><Info size={14} /> Signal shows associations and trends, not medical advice. Illness, travel, alcohol and life stress move these numbers too.</p>
    </>
  )
}

function Small({ label, value, hint }) {
  return (
    <div className={page.kpi}>
      <span className={page.muted}>{label}</span>
      <b className={styles.smallValue}>{value}</b>
      {hint && <span className={page.small}>{hint}</span>}
    </div>
  )
}

const WEIGHT_LABELS = { hrv: 'HRV', sleep: 'sleep score', sleep_duration: 'sleep duration', resting_hr: 'resting HR', body_battery: 'Body Battery' }

function ReadinessExplainer({ readiness, weights }) {
  if (!readiness) {
    return <Card><CardHeader kicker="Today" title="Readiness" /><EmptyState icon={HeartPulse} title="Not enough data">Needs two of HRV, sleep score, resting HR or Body Battery.</EmptyState></Card>
  }
  const tone = READINESS_TONE[readiness.label]
  return (
    <Card>
      <CardHeader kicker={`Readiness · ${formatDate(readiness.date)}`} title="How it's built" actions={<><MethodChip method={readiness.methodology} /><Pill tone={tone.tone} dot={tone.color}>{readiness.label}</Pill></>} />
      <div className={styles.explainer}>
        <Ring value={readiness.score / 100} size={104} stroke={10} color={tone.color} label={`Readiness ${readiness.score}`}>
          <span className={styles.ringNumber}>{readiness.score}</span>
        </Ring>
        <ul className={page.list} style={{ flex: 1 }}>
          {readiness.components.map(c => (
            <li key={c.key} className={styles.component}>
              <div className={page.between}>
                <span><b>{c.label}</b> <span className={page.muted}>× {Math.round(c.weight * 100)}%</span></span>
                <b className="num">{c.score}</b>
              </div>
              <ProgressBar value={c.score / 100} height={5} color="var(--ink-2)" label={`${c.label} score`} />
              <span className={page.muted}>{c.value}{c.unit && ` ${c.unit}`} vs {c.reference}</span>
            </li>
          ))}
        </ul>
      </div>
      <p className={page.note} style={{ marginTop: 10 }}>
        Signal's own estimate, not Garmin Training Readiness. Default weights: {Object.entries(weights).map(([k, w]) => `${WEIGHT_LABELS[k] ?? k} ${Math.round(w * 100)}%`).join(', ')}; missing parts are left out and the rest re-weighted.
      </p>
    </Card>
  )
}

function HrvCard({ hrv }) {
  const latest = hrv.at(-1)
  return (
    <Card>
      <CardHeader kicker="Heart-rate variability" title="Nightly HRV" actions={latest?.status && <Pill dot={latest.status === 'BALANCED' ? 'var(--status-good)' : 'var(--status-warning)'}>{humanizeLabel(latest.status)}</Pill>} />
      {hrv.length > 1 ? (
        <div className={page.stack}>
          <LineChart dates={hrv.map(h => h.date)} format={v => `${Math.round(v)}`} ariaLabel="Nightly HRV against Garmin's balanced baseline band"
            band={{ low: hrv.map(h => h.band_low), high: hrv.map(h => h.band_high), color: 'var(--series-3)', label: 'Balanced range' }}
            series={[
              { key: 'n', label: 'Nightly HRV', color: 'var(--series-1)', values: hrv.map(h => h.value), dots: hrv.length <= 31 },
              { key: 'w', label: '7-day average', color: 'var(--series-7)', values: hrv.map(h => h.weekly_avg), dashed: true },
            ]} />
          <Legend items={[
            { label: 'Nightly HRV (ms)', color: 'var(--series-1)', line: true },
            { label: '7-day average', color: 'var(--series-7)', line: true },
            { label: 'Garmin balanced range', color: 'color-mix(in srgb, var(--series-3) 35%, transparent)' },
          ]} />
        </div>
      ) : <EmptyState icon={HeartPulse} title="No HRV data yet">HRV is measured overnight while you sleep with your watch on.</EmptyState>}
    </Card>
  )
}

function SleepCard({ sleep }) {
  const nights = sleep.slice(-31)
  const data = nights.map(n => ({
    key: n.date, label: formatDate(n.date),
    title: `${formatDate(n.date, { weekday: 'short', day: 'numeric', month: 'short' })}${n.score != null ? ` · score ${Math.round(n.score)}` : ''}`,
    segments: SLEEP_STAGES.map(s => ({ key: s.key, label: s.label, value: (n[s.key] || 0) / 3600, color: s.color })),
  }))
  const scored = nights.filter(n => n.score != null)
  return (
    <Card>
      <CardHeader kicker="Sleep architecture" title="Sleep stages by night"
        actions={scored.length ? <Pill><Moon size={11} /> avg score {Math.round(scored.reduce((s, n) => s + n.score, 0) / scored.length)}</Pill> : null} />
      {nights.length ? (
        <div className={page.stack}>
          <StackedBars data={data} format={v => `${v.toFixed(1)}h`} highlightLast={false} ariaLabel="Hours of deep, light, REM and awake time per night" />
          <Legend items={SLEEP_STAGES.map(s => ({ label: s.label, color: s.color }))} />
        </div>
      ) : <EmptyState icon={Moon} title="No sleep recorded" />}
    </Card>
  )
}

function RhrCard({ rows }) {
  const latest = rows.at(-1)
  return (
    <Card>
      <CardHeader kicker="Cardiac strain" title="Resting heart rate" actions={latest?.baseline && (
        <Pill>{latest.value > latest.baseline ? '+' : ''}{formatNumber(latest.value - latest.baseline)} vs baseline</Pill>
      )} />
      {rows.length > 1 ? (
        <LineChart height={200} dates={rows.map(r => r.date)} ariaLabel="Resting heart rate with 60-day baseline"
          series={[
            { key: 'v', label: 'Resting HR', color: 'var(--series-8)', values: rows.map(r => r.value) },
            { key: 'b', label: '60-day baseline', color: 'var(--muted)', values: rows.map(r => r.baseline), dashed: true },
          ]} />
      ) : <EmptyState icon={Wind} title="No resting HR data" />}
    </Card>
  )
}
