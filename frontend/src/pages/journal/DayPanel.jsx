import { ChevronLeft, ChevronRight, Footprints } from 'lucide-react'
import { useJournalDay } from '../../api/hooks.js'
import { ActivityCard } from '../../components/activity/ActivityCard.jsx'
import { ShareBar } from '../../components/charts/ShareBar.jsx'
import { READINESS_TONE, SLEEP_STAGES } from '../../components/readiness.js'
import { Button, EmptyState, ErrorState, Kicker, Pill, Skeleton } from '../../components/ui/index.jsx'
import { formatHours, formatKm, formatNumber, humanizeLabel } from '../../lib/format.js'
import { EntryForm } from './EntryForm.jsx'
import styles from './journal.module.css'

export function DayPanel({ day, onNavigate }) {
  const query = useJournalDay(day)
  if (query.isPending) return <Skeleton height={480} />
  if (query.isError) return <ErrorState error={query.error} onRetry={query.refetch} />
  const data = query.data
  const w = data.wellness
  const tone = data.readiness ? READINESS_TONE[data.readiness.label] : null

  return (
    <div className={styles.dayPanel}>
      <div className={styles.dayNav}>
        <Button size="small" icon={ChevronLeft} onClick={() => onNavigate(data.prev_date)}>Previous day</Button>
        {data.readiness && <Pill tone={tone.tone} dot={tone.color}>Readiness {data.readiness.score} · {data.readiness.label}</Pill>}
        <Button size="small" onClick={() => data.next_date && onNavigate(data.next_date)} disabled={!data.next_date}>Next day <ChevronRight size={14} /></Button>
      </div>

      <section className={styles.daySection}>
        <Kicker>Training</Kicker>
        {data.activities.length
          ? data.activities.map(a => <ActivityCard key={a.activity_id} activity={a} />)
          : <EmptyState icon={Footprints} title="Rest day">No activities recorded. Recovery is training too.</EmptyState>}
      </section>

      <section className={styles.daySection}>
        <Kicker>Body</Kicker>
        <div className={styles.wellnessGrid}>
          <Metric label="Sleep" value={formatHours(w.sleep.seconds)} hint={w.sleep.score != null ? `score ${Math.round(w.sleep.score)}` : null} />
          <Metric label="HRV" value={w.hrv.value != null ? `${Math.round(w.hrv.value)} ms` : '—'} hint={w.hrv.status ? humanizeLabel(w.hrv.status) : null} />
          <Metric label="Resting HR" value={w.resting_hr != null ? `${Math.round(w.resting_hr)} bpm` : '—'} />
          <Metric label="Stress" value={w.stress != null ? Math.round(w.stress) : '—'} hint="avg level" />
          <Metric label="Body Battery" value={w.body_battery.high != null ? `${w.body_battery.low ?? '—'}–${w.body_battery.high}` : '—'} />
          <Metric label="Steps" value={w.steps ? formatNumber(w.steps.value) : '—'} hint={w.steps?.distance_m ? formatKm(w.steps.distance_m) : null} />
          <Metric label="Floors" value={w.floors_up != null ? Math.round(w.floors_up) : '—'} />
          <Metric label="Intensity" value={w.intensity.moderate != null ? `${Math.round((w.intensity.moderate || 0) + 2 * (w.intensity.vigorous || 0))} min` : '—'} hint="weighted" />
        </div>
        {w.sleep.seconds ? (
          <ShareBar height={10} ariaLabel="Sleep stages" parts={SLEEP_STAGES.map(s => ({ ...s, value: w.sleep[s.key] || 0 }))} format={v => formatHours(v)} />
        ) : null}
      </section>

      <section className={styles.daySection}>
        <Kicker>Journal entry</Kicker>
        <EntryForm key={day} day={day} entry={data.entry} />
      </section>
    </div>
  )
}

function Metric({ label, value, hint }) {
  return (
    <div className={styles.metric}>
      <span>{label}</span>
      <b className="num">{value}</b>
      {hint && <small>{hint}</small>}
    </div>
  )
}
