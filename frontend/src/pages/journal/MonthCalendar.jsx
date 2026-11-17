import { useMemo, useRef } from 'react'
import { PenLine, Trophy } from 'lucide-react'
import { SportIcon } from '../../components/sport/SportIcon.jsx'
import { WEEKDAYS_SHORT, addDays, monthGrid } from '../../lib/dates.js'
import { formatDate } from '../../lib/format.js'
import { LAYERS, MOODS } from './journalMeta.js'
import styles from './journal.module.css'

/** Accessible month grid (role=grid, roving tabindex, arrow-key navigation). */
export function MonthCalendar({ month, days, layer, selected, onSelect, today }) {
  const grid = useMemo(() => monthGrid(month), [month])
  const byDate = useMemo(() => Object.fromEntries(days.map(d => [d.date, d])), [days])
  const maxLoad = useMemo(() => Math.max(0, ...days.map(d => d.load || 0)), [days])
  const refs = useRef({})
  const focusable = selected && byDate[selected] ? selected : days.at(-1)?.date

  const move = (date, delta) => {
    const target = addDays(date, delta)
    if (refs.current[target]) refs.current[target].focus()
  }

  const onKeyDown = (event, date) => {
    const deltas = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }
    if (deltas[event.key]) {
      event.preventDefault()
      move(date, deltas[event.key])
    } else if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onSelect(date)
    }
  }

  const spec = LAYERS[layer]
  return (
    <div className={styles.calendar} role="grid" aria-label={`Journal for ${formatDate(`${month}-01`, { month: 'long', year: 'numeric' })}`}>
      <div className={styles.weekHeader} role="row">
        {WEEKDAYS_SHORT.map(d => <span key={d} role="columnheader">{d}</span>)}
      </div>
      {grid.map((week, w) => (
        <div className={styles.weekRow} role="row" key={w}>
          {week.map((date, i) => {
            if (!date) return <span key={`pad-${w}-${i}`} className={styles.pad} role="gridcell" aria-hidden="true" />
            const day = byDate[date]
            if (!day) {
              return (
                <span key={date} role="gridcell" aria-disabled="true" className={`${styles.cell} ${styles.cellFuture}`}>
                  <span className={styles.dateNum}>{Number(date.slice(8))}</span>
                </span>
              )
            }
            const strength = spec.value(day, maxLoad)
            const mood = day.entry?.mood ? MOODS[day.entry.mood - 1] : null
            const MoodIcon = mood?.icon
            const label = [
              formatDate(date, { weekday: 'long', day: 'numeric', month: 'long' }),
              day.activities.length ? day.activities.map(a => a.sport).join(', ') : 'no activities',
              spec.describe(day),
              day.entry ? 'journal entry' : null,
            ].filter(Boolean).join('; ')
            return (
              <button key={date} type="button" role="gridcell" ref={el => { refs.current[date] = el }}
                className={`${styles.cell} ${date === today ? styles.cellToday : ''} ${date === selected ? styles.cellSelected : ''}`}
                style={{ '--tint': `color-mix(in srgb, ${spec.color} ${Math.round(strength * 42)}%, var(--surface))` }}
                tabIndex={date === focusable ? 0 : -1} aria-label={label} aria-selected={date === selected}
                onClick={() => onSelect(date)} onKeyDown={event => onKeyDown(event, date)}>
                <span className={styles.cellTop}>
                  <span className={styles.dateNum}>{Number(date.slice(8))}</span>
                  <span className={styles.cellMarks}>
                    {day.activities.some(a => a.is_pr) && <Trophy size={11} className={styles.pr} aria-hidden="true" />}
                    {MoodIcon && <MoodIcon size={13} aria-hidden="true" />}
                    {day.entry?.has_note && <PenLine size={11} aria-hidden="true" />}
                  </span>
                </span>
                <span className={styles.cellSports}>
                  {day.activities.slice(0, 3).map(a => <SportIcon key={a.activity_id} sport={a.sport} size={15} />)}
                  {day.activities.length > 3 && <span className={styles.more}>+{day.activities.length - 3}</span>}
                </span>
                {day.steps != null && (
                  <span className={styles.stepTrack} aria-hidden="true">
                    <span className={day.step_goal_met ? styles.stepMet : undefined} style={{ width: `${Math.min(100, (day.steps / (day.step_goal || 10000)) * 100)}%` }} />
                  </span>
                )}
              </button>
            )
          })}
        </div>
      ))}
    </div>
  )
}
