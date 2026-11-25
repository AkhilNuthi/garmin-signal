import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Check, MapPin, PenLine, Thermometer, Trophy, X } from 'lucide-react'
import { useSaveNote } from '../../api/hooks.js'
import { useMode } from '../../app/providers/ModeProvider.jsx'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { formatDuration, formatKm, formatPace, formatRelativeDay, humanizeLabel } from '../../lib/format.js'
import { ShareBar } from '../charts/ShareBar.jsx'
import { RouteSketch } from './RouteSketch.jsx'
import { ZONES } from '../readiness.js'
import { sportMeta } from '../sport/sportMeta.js'
import { Button, Pill, inputClass } from '../ui/index.jsx'
import styles from './activity.module.css'

/** "29 °C · dew 22 °C · ≈4% slower" for an outdoor workout with weather context. */
export function WeatherChip({ weather }) {
  const c = weather?.conditions
  if (!c || c.temp_c == null) return null
  const slower = weather.heat_penalty_pct >= 0.5 ? ` · ≈${weather.heat_penalty_pct}% slower` : ''
  return <Pill title="Home-city weather during the workout and the expected heat slowdown"><Thermometer size={11} /> {Math.round(c.temp_c)} °C · dew {Math.round(c.dew_point_c)} °C{slower}</Pill>
}

/** Rich summary of one activity; `compact` hides the zone bar and note editor. `weather` adds heat context. */
export function ActivityCard({ activity: a, compact = false, weather }) {
  const { icon: Icon, color } = sportMeta(a.sport)
  const pace = a.sport === 'Run' && a.distance_meters && a.duration_seconds ? a.duration_seconds / (a.distance_meters / 1000) : null
  const zoneTotal = (a.zones_s ?? []).reduce((s, z) => s + z, 0)
  return (
    <article className={styles.card}>
      <div className={styles.head}>
        <span className={styles.icon} style={{ color, background: `color-mix(in srgb, ${color} 14%, transparent)` }}><Icon size={18} /></span>
        <div className={styles.titleBlock}>
          <b className={styles.name}>{a.name}</b>
          <span className={styles.meta}>
            {formatRelativeDay(a.date)}{a.start_time && ` · ${a.start_time}`} · {a.sport}
            {a.location_name && <><MapPin size={11} /> {a.location_name}</>}
          </span>
        </div>
        {a.is_pr && <Pill tone="accent"><Trophy size={11} /> PR</Pill>}
        {a.route_preview?.length > 0 && (
          <Link to={`/explorer?activity=${encodeURIComponent(a.activity_id)}`} className={styles.routeLink} title="Open on the Explorer map">
            <RouteSketch lines={a.route_preview} size={compact ? 48 : 64} label={`Route of ${a.name}`} />
            {a.new_tiles > 0 && <Pill tone="accent">+{a.new_tiles} tiles</Pill>}
          </Link>
        )}
      </div>
      <dl className={styles.stats}>
        <div><dt>Time</dt><dd>{formatDuration(a.duration_seconds)}</dd></div>
        {a.distance_meters ? <div><dt>Distance</dt><dd>{formatKm(a.distance_meters, 2)}</dd></div> : null}
        {pace ? <div><dt>Pace</dt><dd>{formatPace(pace)}</dd></div> : null}
        {a.average_hr ? <div><dt>Avg HR</dt><dd>{Math.round(a.average_hr)} bpm</dd></div> : null}
        {a.training_load != null && (
          <div><dt>Load{a.load_source === 'estimated' ? ' ≈' : ''}</dt><dd>{Math.round(a.training_load)}</dd></div>
        )}
      </dl>
      {(a.te_label || a.te_aerobic || weather?.conditions) && (
        <div className={styles.tags}>
          <WeatherChip weather={weather} />
          {a.te_label && <Pill>{humanizeLabel(a.te_label)}</Pill>}
          {a.te_aerobic != null && <Pill>Aerobic TE {a.te_aerobic.toFixed(1)}</Pill>}
          {a.te_anaerobic != null && <Pill>Anaerobic TE {a.te_anaerobic.toFixed(1)}</Pill>}
        </div>
      )}
      {!compact && zoneTotal > 0 && (
        <div className={styles.zones}>
          <ShareBar height={10} ariaLabel="Time in heart-rate zones"
            parts={ZONES.map((z, i) => ({ ...z, value: a.zones_s[i] }))} format={v => formatDuration(v)} />
          <div className={styles.zoneLegend}>
            {ZONES.map((z, i) => a.zones_s[i] > 0 && (
              <span key={z.key}><i style={{ background: z.color }} />Z{i + 1} {Math.round((a.zones_s[i] / zoneTotal) * 100)}%</span>
            ))}
          </div>
        </div>
      )}
      {!compact && <NoteEditor activity={a} />}
    </article>
  )
}

export function NoteEditor({ activity }) {
  const { isDemo } = useMode()
  const save = useSaveNote()
  const { notify } = useToast()
  const [editing, setEditing] = useState(false)
  const [rpe, setRpe] = useState(activity.note?.rpe ?? 5)
  const [note, setNote] = useState(activity.note?.note ?? '')

  if (!editing) {
    return (
      <div className={styles.noteRow}>
        {activity.note ? (
          <button type="button" className={styles.savedNote} onClick={() => !isDemo && setEditing(true)} disabled={isDemo}>
            <span className={styles.rpe}>RPE {activity.note.rpe}</span>
            <span className={styles.truncate}>{activity.note.note || 'Effort logged'}</span>
          </button>
        ) : (
          <Button size="small" variant="ghost" icon={PenLine} onClick={() => setEditing(true)} disabled={isDemo}
            title={isDemo ? 'Demo data is read-only' : 'How hard did it feel?'}>
            {isDemo ? 'Effort notes are read-only in demo' : 'Add how it felt (RPE)'}
          </Button>
        )}
      </div>
    )
  }

  const submit = event => {
    event.preventDefault()
    save.mutate({ activityId: activity.activity_id, rpe: Number(rpe), note }, {
      onSuccess: () => { setEditing(false); notify('Effort saved') },
      onError: error => notify(error.message, 'error'),
    })
  }

  return (
    <form className={styles.noteForm} onSubmit={submit}>
      <label className={styles.rpeLabel}>
        <span>Perceived effort <b>{rpe}</b>/10</span>
        <input type="range" min="1" max="10" value={rpe} onChange={e => setRpe(e.target.value)} />
      </label>
      <input className={inputClass} value={note} maxLength={500} onChange={e => setNote(e.target.value)} placeholder="Short note (optional)" />
      <div className={styles.noteActions}>
        <Button size="small" variant="primary" type="submit" icon={Check} disabled={save.isPending}>Save</Button>
        <Button size="small" variant="ghost" icon={X} onClick={() => setEditing(false)}>Cancel</Button>
      </div>
    </form>
  )
}
