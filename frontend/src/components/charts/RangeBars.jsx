import { useState } from 'react'
import { formatDate } from '../../lib/format.js'
import { linear } from '../../lib/scales.js'
import { ChartTooltip } from './Tooltip.jsx'
import { useElementWidth } from './useChartFrame.js'
import styles from './charts.module.css'

const PAD = { top: 10, right: 6, bottom: 22, left: 36 }

/**
 * Floating low→high bars per day (e.g. Body Battery range) on a fixed 0–100 scale.
 * @param {{ data: { date: string, low: number|null, high: number|null }[], color: string, height?: number, ariaLabel: string, unit?: string }} props
 */
export function RangeBars({ data, color, height = 200, ariaLabel, unit = '' }) {
  const [ref, width] = useElementWidth()
  const [hover, setHover] = useState(null)
  const y = linear([0, 100], [height - PAD.bottom, PAD.top])
  const band = (width - PAD.left - PAD.right) / Math.max(1, data.length)
  const w = Math.max(3, Math.min(14, band * 0.55))
  const labels = [0, Math.floor((data.length - 1) / 2), data.length - 1]

  return (
    <div className={styles.frame} ref={ref}>
      <svg className={styles.svg} width={width} height={height} role="img" aria-label={ariaLabel}>
        {[0, 25, 50, 75, 100].map(t => (
          <g key={t}>
            <line className={t === 0 ? styles.axis : styles.grid} x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} />
            <text className={styles.tick} x={PAD.left - 8} y={y(t)} dy="0.32em" textAnchor="end">{t}</text>
          </g>
        ))}
        {data.map((d, i) => {
          const cx = PAD.left + band * i + band / 2
          const low = d.low ?? d.high
          return (
            <g key={d.date} className={hover !== null && hover !== i ? styles.dimmed : undefined}>
              {d.high != null && (
                <rect x={cx - w / 2} y={y(d.high)} width={w} height={Math.max(2, y(low) - y(d.high))} rx={Math.min(4, w / 2)} fill={color} />
              )}
              {labels.includes(i) && (
                <text className={styles.tick} x={cx} y={height - 6} textAnchor={i === 0 ? 'start' : i === data.length - 1 ? 'end' : 'middle'}>
                  {formatDate(d.date)}
                </text>
              )}
              <rect className={styles.hit} x={cx - band / 2} y={PAD.top} width={band} height={height - PAD.top - PAD.bottom}
                onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} />
            </g>
          )
        })}
      </svg>
      {hover !== null && data[hover] && (
        <ChartTooltip x={Math.min(Math.max(PAD.left + band * hover + band / 2, 80), width - 80)} y={y(data[hover].high ?? 0)}
          title={formatDate(data[hover].date, { weekday: 'short', day: 'numeric', month: 'short' })}
          rows={[{ label: 'Peak', value: `${data[hover].high ?? '—'}${unit}`, color }, { label: 'Low', value: `${data[hover].low ?? '—'}${unit}` }]} />
      )}
    </div>
  )
}
