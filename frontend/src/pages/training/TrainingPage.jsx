import { useMemo, useState } from 'react'
import { Info, Trophy } from 'lucide-react'
import { useTraining } from '../../api/hooks.js'
import { Donut } from '../../components/charts/Donut.jsx'
import { LineChart } from '../../components/charts/LineChart.jsx'
import { ShareBar } from '../../components/charts/ShareBar.jsx'
import { StackedBars } from '../../components/charts/StackedBars.jsx'
import { Legend } from '../../components/charts/Tooltip.jsx'
import { ACWR_TONE, ZONES } from '../../components/readiness.js'
import { SportIcon } from '../../components/sport/SportIcon.jsx'
import { orderSports, sportMeta } from '../../components/sport/sportMeta.js'
import { Card, CardHeader, EmptyState, ErrorState, InfoTip, MethodChip, Pill, Segmented, Skeleton } from '../../components/ui/index.jsx'
import { formatDate, formatDuration, formatNumber, formatPace, formatTime, humanizeLabel } from '../../lib/format.js'
import page from '../page.module.css'
import { ActivityLog } from './ActivityLog.jsx'
import { ForecastCard } from './ForecastCard.jsx'
import { HeatCard } from './HeatCard.jsx'
import styles from './training.module.css'

const PERIODS = [[30, '30 days'], [90, '90 days'], [365, '1 year']]
const VOLUME_METRICS = [['hours', 'Hours'], ['km', 'Distance'], ['load', 'Load']]

export default function TrainingPage() {
  const [days, setDays] = useState(90)
  const [sport, setSport] = useState('')
  const query = useTraining(days, sport || undefined)
  const sports = useMemo(() => orderSports(query.data?.sports.map(s => s.sport) ?? []), [query.data])

  return (
    <div className={page.page}>
      <header className={page.header}>
        <div>
          <div className={page.eyebrow}>Training</div>
          <h2 className={page.title}>Every sport, one picture.</h2>
          <p className={page.subtitle}>Volume, load and intensity across running, court and field sports.</p>
        </div>
        <div className={page.controls}>
          <Segmented label="Period" value={days} onChange={setDays} options={PERIODS} />
          <select className={styles.select} value={sport} onChange={e => setSport(e.target.value)} aria-label="Filter by sport">
            <option value="">All sports</option>
            {(sport && !sports.includes(sport) ? [...sports, sport] : sports).map(s => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
      </header>
      {query.isPending ? <Skeleton height={600} /> : query.isError ? <ErrorState error={query.error} onRetry={query.refetch} /> : (
        <TrainingContent data={query.data} sport={sport} />
      )}
    </div>
  )
}

function TrainingContent({ data, sport }) {
  const k = data.kpis
  return (
    <>
      <div className={page.grid4}>
        <Kpi label="Sessions" value={k.sessions} hint={`${k.active_days} active days`} />
        <Kpi label="Training time" value={formatNumber(k.hours, 1)} unit="h" />
        <Kpi label="Run distance" value={formatNumber(k.run_km, 1)} unit="km" />
        <Kpi label="Avg weekly load" value={formatNumber(k.avg_weekly_load)} hint={data.load_method.garmin_share != null && data.load_method.garmin_share < 1 ? 'some sessions estimated' : 'Garmin training load'} />
      </div>
      <div className={page.wideLeft}>
        <WeeklyVolume weekly={data.weekly} />
        <SportMix sports={data.sports} />
      </div>
      <div className={page.wideLeft}>
        <LoadCard load={data.load} />
        <ZonesCard zones={data.zones} teLabels={data.te_labels} />
      </div>
      <div className={page.grid3}>
        <ForecastCard forecast={data.forecast} />
        <Vo2Card series={data.vo2max} />
        <RecordsCard records={data.records} prCount={data.pr_count} />
      </div>
      <HeatCard days={data.period_days} />
      <ActivityLog key={`${data.period_days}-${sport}`} days={data.period_days} sport={sport} />
    </>
  )
}

function Kpi({ label, value, unit, hint }) {
  return (
    <div className={page.kpi}>
      <span className={page.muted}>{label}</span>
      <span className={styles.kpiValue}>{value}{unit && <small> {unit}</small>}</span>
      {hint && <span className={page.small}>{hint}</span>}
    </div>
  )
}

function WeeklyVolume({ weekly }) {
  const [metric, setMetric] = useState('hours')
  const sports = orderSports([...new Set(weekly.flatMap(w => Object.keys(w.by_sport)))])
  const format = { hours: v => `${v.toFixed(v < 10 ? 1 : 0)}h`, km: v => `${Math.round(v)} km`, load: v => `${Math.round(v)}` }[metric]
  const data = weekly.map(w => ({
    key: w.week, label: formatDate(w.week), title: `Week of ${formatDate(w.week, { day: 'numeric', month: 'long' })}`,
    segments: sports.map(s => ({ key: s, label: s, value: w.by_sport[s]?.[metric] ?? 0, color: sportMeta(s).color })),
  }))
  return (
    <Card>
      <CardHeader kicker="The big picture" title="Weekly volume" actions={<Segmented label="Volume metric" value={metric} onChange={setMetric} options={VOLUME_METRICS} />} />
      {weekly.some(w => w.sessions) ? (
        <div className={page.stack}>
          <StackedBars data={data} format={format} ariaLabel={`Weekly training ${metric} by sport`} />
          <Legend items={sports.map(s => ({ label: s, color: sportMeta(s).color }))} />
        </div>
      ) : <EmptyState title="No sessions in this period" />}
    </Card>
  )
}

function SportMix({ sports }) {
  const [active, setActive] = useState(null)
  const total = sports.reduce((s, x) => s + x.hours, 0)
  const ordered = orderSports(sports.map(s => s.sport)).map(name => sports.find(s => s.sport === name))
  const focus = sports.find(s => s.sport === active)
  return (
    <Card>
      <CardHeader kicker="How you move" title="Sport mix" actions={<InfoTip>Share of training time. Heart-rate based load can miss bursts, jumps and changes of direction in court and field sports — add RPE notes for context.</InfoTip>} />
      {sports.length ? (
        <div className={styles.mix}>
          <Donut data={ordered.map(s => ({ key: s.sport, label: s.sport, value: s.hours, color: sportMeta(s.sport).color }))} onHover={setActive}
            ariaLabel={`Sport mix: ${ordered.map(s => `${s.sport} ${Math.round((s.hours / total) * 100)}%`).join(', ')}`}>
            <span className={styles.donutValue}>{formatNumber(focus ? focus.hours : total, 1)}</span>
            <span className={page.muted}>{focus ? `${focus.sport} hours` : 'hours'}</span>
          </Donut>
          <ul className={`${page.list} ${styles.mixList}`}>
            {ordered.map(s => (
              <li key={s.sport} onMouseEnter={() => setActive(s.sport)} onMouseLeave={() => setActive(null)} className={active && active !== s.sport ? styles.faded : undefined}>
                <SportIcon sport={s.sport} />
                <span className={page.truncate} style={{ flex: 1 }}>{s.sport}</span>
                <span className={page.small}>{s.sessions}×</span>
                <b className="num">{Math.round((s.hours / total) * 100)}%</b>
              </li>
            ))}
          </ul>
        </div>
      ) : <EmptyState title="Nothing logged yet" />}
    </Card>
  )
}

function LoadCard({ load }) {
  const acwr = load.acwr
  const tone = acwr.band ? ACWR_TONE[acwr.band] : null
  const dates = load.acute.map(p => p.date)
  return (
    <Card>
      <CardHeader kicker="Load balance" title="Acute vs chronic load" actions={
        <>
          <MethodChip method={load.methodology} />
          <InfoTip>Acute and chronic are exponentially weighted 7- and 28-day loads, shown as weekly equivalents; their ratio (ACWR) compares this week with what you're used to. Fitness (42-day) and fatigue (7-day) follow Banister's model, and form is yesterday's fitness minus fatigue. ACWR's link to injury is debated, so read it as context, not risk.</InfoTip>
        </>
      } />
      <div className={styles.acwrRow}>
        <div>
          <div className={styles.acwrValue}>{acwr.ratio != null ? acwr.ratio.toFixed(2) : '—'}</div>
          <div className={page.muted}>acute : chronic</div>
        </div>
        {tone ? <Pill dot={tone.color}>{acwr.label}</Pill> : <Pill>{acwr.label}</Pill>}
        <div className={page.small}>This week <b>{Math.round(acwr.acute)}</b> · usual week <b>{Math.round(acwr.chronic)}</b></div>
      </div>
      {load.form?.available && (
        <div className={page.small} style={{ marginBottom: 8 }}>
          Fitness <b className="num">{Math.round(load.form.fitness)}</b> · fatigue <b className="num">{Math.round(load.form.fatigue)}</b> · form <b className="num">{load.form.form > 0 ? '+' : ''}{Math.round(load.form.form)}</b>
        </div>
      )}
      {dates.length > 1 && (
        <>
          <LineChart dates={dates} ariaLabel="Rolling 7-day load compared with 28-day average weekly load"
            series={[
              { key: 'acute', label: '7-day load', color: 'var(--series-2)', values: load.acute.map(p => p.value) },
              { key: 'chronic', label: 'Usual week (28d)', color: 'var(--series-1)', values: load.chronic.map(p => p.value), dashed: true },
            ]} />
          <Legend items={[{ label: '7-day load', color: 'var(--series-2)', line: true }, { label: 'Usual week (28-day average)', color: 'var(--series-1)', line: true }]} />
        </>
      )}
    </Card>
  )
}

function ZonesCard({ zones, teLabels }) {
  const total = zones.total_s.reduce((s, z) => s + z, 0)
  const bySport = orderSports(Object.keys(zones.by_sport)).filter(s => zones.by_sport[s].some(Boolean))
  return (
    <Card>
      <CardHeader kicker="Intensity" title="Heart-rate zones" />
      {total ? (
        <div className={page.stackLg}>
          <div className={page.stack}>
            <ShareBar height={18} ariaLabel="Time in each heart-rate zone" parts={ZONES.map((z, i) => ({ ...z, value: zones.total_s[i] }))} format={formatDuration} />
            <div className={styles.zoneRow}>
              {ZONES.map((z, i) => (
                <span key={z.key}><i style={{ background: z.color }} />Z{i + 1} <b>{Math.round((zones.total_s[i] / total) * 100)}%</b></span>
              ))}
            </div>
          </div>
          <div className={page.stack}>
            {bySport.map(s => (
              <div key={s} className={styles.sportZones}>
                <span className={page.row} style={{ gap: 6 }}><SportIcon sport={s} size={13} />{s}</span>
                <ShareBar height={8} ariaLabel={`${s} zones`} parts={ZONES.map((z, i) => ({ ...z, value: zones.by_sport[s][i] }))} format={formatDuration} />
              </div>
            ))}
          </div>
          {teLabels.length > 0 && (
            <div className={page.stack}>
              <span className={page.muted}>Training effect focus</span>
              <div className={styles.teRow}>{teLabels.map(t => <Pill key={t.label}>{humanizeLabel(t.label)} <b>{t.count}</b></Pill>)}</div>
            </div>
          )}
        </div>
      ) : <EmptyState title="No zone data">Zone times appear for activities recorded with heart rate.</EmptyState>}
    </Card>
  )
}

function Vo2Card({ series }) {
  const latest = series.at(-1)
  return (
    <Card>
      <CardHeader kicker="Fitness" title="VO₂ max" />
      {series.length > 1 ? (
        <div className={page.stack}>
          <div className={styles.kpiValue}>{latest.value.toFixed(1)}<small> ml/kg/min</small></div>
          <LineChart height={150} dates={series.map(p => p.date)} format={v => v.toFixed(0)} ariaLabel="VO2 max trend"
            series={[{ key: 'vo2', label: 'VO₂ max', color: 'var(--series-3)', values: series.map(p => p.value), dots: series.length < 40 }]} />
        </div>
      ) : (
        <EmptyState icon={Info} title={latest ? `${latest.value.toFixed(1)} ml/kg/min` : 'No VO₂ max yet'}>
          Garmin estimates VO₂ max after outdoor runs with heart rate. Sync to fill this trend.
        </EmptyState>
      )}
    </Card>
  )
}

function RecordsCard({ records, prCount }) {
  const display = r => r.unit === 'sec/km' ? formatPace(r.value) : r.unit === 'sec' ? formatTime(r.value) : `${formatNumber(r.value, r.unit === 'km' ? 2 : 0)}${r.unit ? ` ${r.unit}` : ''}`
  return (
    <Card>
      <CardHeader kicker="Hall of fame" title="Personal records" actions={prCount ? <Pill tone="accent"><Trophy size={11} /> {prCount} Garmin PRs</Pill> : null} />
      {records.length ? (
        <ul className={page.list}>
          {records.map(r => (
            <li key={r.id}>
              <Trophy size={15} className={styles.trophy} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className={page.truncate}><b>{r.title}</b></div>
                <span className={page.muted}>{formatDate(r.date, { day: 'numeric', month: 'short', year: 'numeric' })}</span>
              </div>
              <b className="num">{display(r)}</b>
            </li>
          ))}
        </ul>
      ) : <EmptyState title="Records appear as you train" />}
    </Card>
  )
}
