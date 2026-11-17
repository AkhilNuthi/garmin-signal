import { useMemo, useState } from 'react'
import { parseISODate } from '../../lib/dates.js'
import { formatDate } from '../../lib/format.js'
import { ChartTooltip } from './Tooltip.jsx'
import styles from './charts.module.css'

const CELL = 12
const GAP = 3
const TOP = 16
const LEFT = 26
const STEPS = 5
const DAY_LABELS = ['Mon', '', 'Wed', '', 'Fri', '', '']

/** Quantise into sequential steps; zero stays at the surface-like step 0. */
function level(value, max) {
  if (!value || max <= 0) return 0
  return Math.min(STEPS, Math.max(1, Math.ceil((value / max) * STEPS)))
}

/**
 * GitHub-style year grid (weeks as columns, Monday first) in a single sequential hue.
 * @param {{ days: { date: string, value: number }[], max: number, format: (v: number) => string,
 *           onSelect?: (date: string) => void, ariaLabel: string, selected?: string|null }} props
 */
export function CalendarHeatmap({ days, max, format, onSelect, ariaLabel, selected }) {
  const [hover, setHover] = useState(null)
  const layout = useMemo(() => {
    if (!days.length) return { cells: [], weeks: 0, months: [] }
    const offset = (parseISODate(days[0].date).getDay() + 6) % 7
    const cells = days.map((d, i) => {
      const slot = i + offset
      return { ...d, col: Math.floor(slot / 7), row: slot % 7 }
    })
    const months = []
    cells.forEach(c => {
      if (c.date.endsWith('-01') || c === cells[0]) months.push({ col: c.col, label: formatDate(c.date, { month: 'short' }) })
    })
    return { cells, weeks: cells.at(-1).col + 1, months: months.filter((m, i, a) => i === 0 || m.col - a[i - 1].col >= 3) }
  }, [days])

  const width = LEFT + layout.weeks * (CELL + GAP)
  const height = TOP + 7 * (CELL + GAP)
  const active = hover !== null ? layout.cells[hover] : null

  return (
    <div className={styles.frame}>
      <div className={styles.heatmapScroll}>
        <svg width={width} height={height} role="img" aria-label={ariaLabel}>
          {layout.months.map(m => (
            <text key={`${m.col}-${m.label}`} className={styles.tick} x={LEFT + m.col * (CELL + GAP)} y={10}>{m.label}</text>
          ))}
          {DAY_LABELS.map((label, row) => label && (
            <text key={label} className={styles.tick} x={0} y={TOP + row * (CELL + GAP) + CELL - 2}>{label}</text>
          ))}
          {layout.cells.map((c, i) => (
            <rect key={c.date} className={styles.heatCell} x={LEFT + c.col * (CELL + GAP)} y={TOP + c.row * (CELL + GAP)} width={CELL} height={CELL}
              fill={`var(--seq-${level(c.value, max)})`} tabIndex={onSelect ? 0 : -1}
              stroke={selected === c.date ? 'var(--ink)' : undefined} strokeWidth={selected === c.date ? 1.5 : undefined}
              aria-label={`${formatDate(c.date, { weekday: 'short', day: 'numeric', month: 'short' })}: ${format(c.value)}`}
              onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(i)} onBlur={() => setHover(null)}
              onClick={() => onSelect?.(c.date)} onKeyDown={e => (e.key === 'Enter' || e.key === ' ') && onSelect?.(c.date)} />
          ))}
        </svg>
      </div>
      {active && (
        <ChartTooltip x={Math.min(LEFT + active.col * (CELL + GAP) + CELL / 2, width - 70)} y={TOP + active.row * (CELL + GAP)}
          title={formatDate(active.date, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' })}
          rows={[{ label: 'Value', value: format(active.value) }]} />
      )}
    </div>
  )
}

export function HeatmapScale({ lowLabel = 'Less', highLabel = 'More' }) {
  return (
    <div className={styles.heatScale} aria-hidden="true">
      {lowLabel}
      {Array.from({ length: STEPS + 1 }, (_, i) => <i key={i} style={{ background: `var(--seq-${i})` }} />)}
      {highLabel}
    </div>
  )
}
