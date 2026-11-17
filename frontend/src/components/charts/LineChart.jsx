import { useState } from 'react'
import { formatDate } from '../../lib/format.js'
import { linear, niceTicks } from '../../lib/scales.js'
import { ChartTooltip } from './Tooltip.jsx'
import { useElementWidth } from './useChartFrame.js'
import styles from './charts.module.css'

const PAD = { top: 12, right: 10, bottom: 22, left: 36 }

/**
 * Date-indexed line chart with an optional shaded band (e.g. a baseline range),
 * crosshair hover and a single y axis.
 * @param {{
 *   dates: string[],
 *   series: { key: string, label: string, color: string, values: (number|null)[], dashed?: boolean, dots?: boolean }[],
 *   band?: { low: (number|null)[], high: (number|null)[], color: string, label: string },
 *   height?: number, format?: (v: number) => string, ariaLabel: string, yDomain?: [number, number]
 * }} props
 */
export function LineChart({ dates, series, band, height = 220, format = v => String(Math.round(v)), ariaLabel, yDomain }) {
  const [ref, width] = useElementWidth()
  const [hover, setHover] = useState(null)
  const all = [
    ...series.flatMap(s => s.values),
    ...(band ? [...band.low, ...band.high] : []),
  ].filter(v => v != null && Number.isFinite(v))
  const [lo, hi] = [Math.min(...all), Math.max(...all)]
  const pad = (hi - lo) * 0.12 || 2
  // Explicit domains are used as-is; otherwise pad the data range but never invent negative values.
  const ticks = yDomain ? niceTicks(yDomain[0], yDomain[1], 4) : niceTicks(lo >= 0 ? Math.max(0, lo - pad) : lo - pad, hi + pad, 4)
  const y = linear([ticks[0], ticks.at(-1)], [height - PAD.bottom, PAD.top])
  const x = linear([0, Math.max(1, dates.length - 1)], [PAD.left + 4, width - PAD.right - 4])

  const path = values => {
    let d = ''
    values.forEach((v, i) => {
      if (v == null) return
      const prev = values[i - 1]
      d += `${prev == null || i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(v).toFixed(1)}`
    })
    return d
  }
  const bandPath = band && (() => {
    const idx = dates.map((_, i) => i).filter(i => band.low[i] != null && band.high[i] != null)
    if (!idx.length) return ''
    return `M${idx.map(i => `${x(i)},${y(band.high[i])}`).join('L')}L${[...idx].reverse().map(i => `${x(i)},${y(band.low[i])}`).join('L')}Z`
  })()
  const labelIdx = [0, Math.floor((dates.length - 1) / 2), dates.length - 1].filter((v, i, a) => dates[v] && a.indexOf(v) === i)

  const onMove = event => {
    const box = event.currentTarget.getBoundingClientRect()
    const i = Math.round(((event.clientX - box.left) - PAD.left - 4) / ((width - PAD.left - PAD.right - 8) / Math.max(1, dates.length - 1)))
    setHover(Math.max(0, Math.min(dates.length - 1, i)))
  }

  if (!dates.length) return null
  return (
    <div className={styles.frame} ref={ref}>
      <svg className={styles.svg} width={width} height={height} role="img" aria-label={ariaLabel}>
        {ticks.map(t => (
          <g key={t}>
            <line className={styles.grid} x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} />
            <text className={styles.tick} x={PAD.left - 8} y={y(t)} dy="0.32em" textAnchor="end">{format(t)}</text>
          </g>
        ))}
        {bandPath && <path d={bandPath} fill={band.color} opacity="0.16" />}
        {series.map(s => (
          <g key={s.key}>
            <path d={path(s.values)} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round"
              strokeDasharray={s.dashed ? '4 4' : undefined} />
            {s.dots && s.values.map((v, i) => v != null && (
              <circle key={dates[i]} cx={x(i)} cy={y(v)} r="2.6" fill={s.color} stroke="var(--surface)" strokeWidth="1.5" />
            ))}
          </g>
        ))}
        {labelIdx.map(i => (
          <text key={i} className={styles.tick} x={x(i)} y={height - 6} textAnchor={i === 0 ? 'start' : i === dates.length - 1 ? 'end' : 'middle'}>
            {formatDate(dates[i])}
          </text>
        ))}
        {hover !== null && (
          <g>
            <line className={styles.crosshair} x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={height - PAD.bottom} />
            {series.map(s => s.values[hover] != null && (
              <circle key={s.key} cx={x(hover)} cy={y(s.values[hover])} r="4.5" fill={s.color} stroke="var(--surface)" strokeWidth="2" />
            ))}
          </g>
        )}
        <rect className={styles.hit} x={PAD.left} y={PAD.top} width={width - PAD.left - PAD.right} height={height - PAD.top - PAD.bottom}
          onMouseMove={onMove} onMouseLeave={() => setHover(null)} />
      </svg>
      {hover !== null && (
        <ChartTooltip
          x={Math.min(Math.max(x(hover), 80), width - 80)}
          y={PAD.top + 8}
          title={formatDate(dates[hover], { weekday: 'short', day: 'numeric', month: 'short' })}
          rows={[
            ...series.map(s => ({ label: s.label, value: s.values[hover] != null ? format(s.values[hover]) : '—', color: s.color })),
            ...(band && band.low[hover] != null ? [{ label: band.label, value: `${format(band.low[hover])}–${format(band.high[hover])}`, color: band.color }] : []),
          ]}
        />
      )}
    </div>
  )
}
