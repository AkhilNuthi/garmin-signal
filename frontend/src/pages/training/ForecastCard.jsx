import { useState } from 'react'
import { ChevronDown, Plus, Settings2, Target, Trash2 } from 'lucide-react'
import { useAddResult, useDeleteResult, useResults, useSavePreferences } from '../../api/hooks.js'
import { useMode } from '../../app/providers/ModeProvider.jsx'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { Button, Card, CardHeader, Drawer, EmptyState, Field, MethodChip, Pill, inputClass } from '../../components/ui/index.jsx'
import { todayISO } from '../../lib/dates.js'
import { formatDate, formatGap, formatTime, timeToSeconds } from '../../lib/format.js'
import page from '../page.module.css'
import styles from './training.module.css'

export function ForecastCard({ forecast }) {
  const { isDemo } = useMode()
  const [drawer, setDrawer] = useState(null)
  const [showEvidence, setShowEvidence] = useState(false)

  return (
    <Card>
      <CardHeader kicker="Run-specific" title="10K reality check" actions={
        <>
          <MethodChip method={forecast.methodology} />
          <Button iconOnly size="small" variant="ghost" icon={Settings2} aria-label="Garmin 10K comparison" onClick={() => setDrawer('garmin')} disabled={isDemo} />
          <Button size="small" icon={Plus} onClick={() => setDrawer('results')}>Results</Button>
        </>
      } />
      {forecast.available ? (
        <div className={page.stack}>
          <div className={page.between}>
            <div>
              <div className={styles.forecastTime}>{formatTime(forecast.estimate_seconds)}</div>
              <span className={page.muted}>range {formatTime(forecast.low_seconds)}–{formatTime(forecast.high_seconds)}</span>
            </div>
            <Pill dot={forecast.confidence === 'Moderate' ? 'var(--status-good)' : 'var(--status-warning)'}>{forecast.confidence} confidence</Pill>
          </div>
          {forecast.garmin_seconds && (
            <div className={styles.compare}>
              <span>Garmin predicts</span><b>{formatTime(forecast.garmin_seconds)}</b>
              <span className={page.muted}>{formatGap(forecast.garmin_seconds - forecast.estimate_seconds)}</span>
            </div>
          )}
          {forecast.vo2max_check && (
            <div className={styles.compare}>
              <span>VO₂max {forecast.vo2max_check.vo2max} suggests</span><b>{formatTime(forecast.vo2max_check.seconds)}</b>
              <span className={page.muted}>{forecast.vo2max_check.agrees ? 'inside your range' : 'outside your range'}</span>
            </div>
          )}
          <p className={page.note}>{forecast.explanation}</p>
          <button type="button" className={styles.evidenceToggle} onClick={() => setShowEvidence(v => !v)} aria-expanded={showEvidence}>
            {showEvidence ? 'Hide' : 'Show'} {forecast.evidence_count} supporting efforts <ChevronDown size={13} className={showEvidence ? styles.rotated : undefined} />
          </button>
          {showEvidence && (
            <ul className={page.list}>
              {forecast.evidence.map((e, i) => (
                <li key={`${e.date}-${i}`}>
                  <span className={page.muted} style={{ width: 52 }}>{formatDate(e.date)}</span>
                  <span className={page.truncate} style={{ flex: 1 }}>{e.label}</span>
                  <span className={page.small}>{e.distance_km.toFixed(2)} km</span>
                  <b className="num">{formatTime(e.time_seconds)}</b>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : <EmptyState icon={Target} title="Not enough evidence yet">{forecast.explanation}</EmptyState>}
      {drawer === 'garmin' && <GarminDrawer current={forecast.garmin_seconds} onClose={() => setDrawer(null)} />}
      {drawer === 'results' && <ResultsDrawer onClose={() => setDrawer(null)} />}
    </Card>
  )
}

function GarminDrawer({ current, onClose }) {
  const save = useSavePreferences()
  const { notify } = useToast()
  const [minutes, setMinutes] = useState(current ? String(current / 60) : '')
  const submit = event => {
    event.preventDefault()
    save.mutate({ garmin_10k_minutes: minutes ? Number(minutes) : null }, {
      onSuccess: () => { notify('Garmin comparison saved'); onClose() },
      onError: error => notify(error.message, 'error'),
    })
  }
  return (
    <Drawer kicker="10K reality check" title="Garmin's 10K prediction" onClose={onClose}>
      <form className={page.stackLg} onSubmit={submit}>
        <p className={page.small}>Type the 10K time shown in Garmin Connect. The Personal API doesn't expose race predictions, so this is entered by hand.</p>
        <Field label="Predicted minutes">
          <input className={inputClass} type="number" min="1" step="0.1" value={minutes} onChange={e => setMinutes(e.target.value)} placeholder="e.g. 53" />
        </Field>
        <Button type="submit" variant="primary" disabled={save.isPending}>Save comparison</Button>
      </form>
    </Drawer>
  )
}

function ResultsDrawer({ onClose }) {
  const { isDemo } = useMode()
  const results = useResults()
  const add = useAddResult()
  const remove = useDeleteResult()
  const { notify } = useToast()
  const [form, setForm] = useState({ event_date: todayISO(), distance_meters: '10000', time: '', label: 'Race or time trial' })
  const seconds = timeToSeconds(form.time)
  const set = key => event => setForm(f => ({ ...f, [key]: event.target.value }))

  const submit = event => {
    event.preventDefault()
    add.mutate({ event_date: form.event_date, distance_meters: Number(form.distance_meters), time_seconds: seconds, label: form.label }, {
      onSuccess: () => { notify('Result added'); setForm(f => ({ ...f, time: '' })) },
      onError: error => notify(error.message, 'error'),
    })
  }

  return (
    <Drawer kicker="10K reality check" title="Races & time trials" onClose={onClose}>
      <div className={page.stackLg}>
        <p className={page.small}>Real efforts anchor the projection far better than training runs.</p>
        {results.data?.length ? (
          <ul className={page.list}>
            {results.data.map(r => (
              <li key={r.result_id ?? r.event_date}>
                <span className={page.muted} style={{ width: 70 }}>{formatDate(r.event_date, { day: 'numeric', month: 'short', year: '2-digit' })}</span>
                <span className={page.truncate} style={{ flex: 1 }}>{r.label} · {(r.distance_meters / 1000).toFixed(1)} km</span>
                <b className="num">{formatTime(r.time_seconds)}</b>
                {!isDemo && <Button iconOnly size="small" variant="ghost" icon={Trash2} aria-label="Delete result" onClick={() => remove.mutate(r.result_id)} />}
              </li>
            ))}
          </ul>
        ) : <EmptyState title="No results logged" />}
        {isDemo ? <p className={page.muted}>Demo results are read-only. Switch to My data to log your own.</p> : (
          <form className={page.stack} onSubmit={submit}>
            <Field label="Date"><input className={inputClass} type="date" max={todayISO()} value={form.event_date} onChange={set('event_date')} required /></Field>
            <Field label="Distance (metres)"><input className={inputClass} type="number" min="3000" step="1" value={form.distance_meters} onChange={set('distance_meters')} required /></Field>
            <Field label="Finish time (MM:SS or HH:MM:SS)"><input className={inputClass} value={form.time} onChange={set('time')} placeholder="e.g. 25:10" required /></Field>
            <Field label="Label"><input className={inputClass} value={form.label} maxLength={80} onChange={set('label')} /></Field>
            <Button type="submit" variant="primary" icon={Plus} disabled={!seconds || add.isPending}>Add result</Button>
          </form>
        )}
      </div>
    </Drawer>
  )
}
