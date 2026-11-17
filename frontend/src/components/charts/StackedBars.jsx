import { useState } from 'react'
import { linear, niceTicks } from '../../lib/scales.js'
import { ChartTooltip } from './Tooltip.jsx'
import { useElementWidth } from './useChartFrame.js'
import styles from './charts.module.css'

const PAD = { top: 10, right: 6, bottom: 22, left: 36 }
const GAP = 2 // surface gap between stacked segments
const RADIUS = 4

/**
 * Vertical stacked bars with one y axis and per-column hover.
 * @param {{ data: { key: string, label: string, title?: string, segments: { key: string, label: string, value: number, color: string }[] }[],
 *           height?: number, format?: (v: number) => string, ariaLabel: string, highlightLast?: boolean }} props
 */
export function StackedBars({ data, height = 220, format = v => v.toFixed(1), ariaLabel, highlightLast = true }) {
  const [ref, width] = useElementWidth()
  const [hover, setHover] = useState(null)
  const totals = data.map(d => d.segments.reduce((sum, s) => sum + s.value, 0))
  const ticks = niceTicks(0, Math.max(1, ...totals), 4)
  const yMax = ticks.at(-1) || 1
  const y = linear([0, yMax], [height - PAD.bottom, PAD.top])
  const band = (width - PAD.left - PAD.right) / Math.max(1, data.length)
  const barWidth = Math.max(4, Math.min(36, band * 0.62))
  const labelEvery = Math.ceil(data.length / Math.max(1, Math.floor((width - PAD.left) / 52)))

  return (
    <div className={styles.frame} ref={ref}>
      <svg className={styles.svg} width={width} height={height} role="img" aria-label={ariaLabel}>
        {ticks.map(t => (
          <g key={t}>
            <line className={t === 0 ? styles.axis : styles.grid} x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} />
            <text className={styles.tick} x={PAD.left - 8} y={y(t)} dy="0.32em" textAnchor="end">{format(t)}</text>
          </g>
        ))}
        {data.map((column, i) => {
          const cx = PAD.left + band * i + band / 2
          let base = y(0)
          const visible = column.segments.filter(s => s.value > 0)
          return (
            <g key={column.key} className={hover !== null && hover !== i ? styles.dimmed : undefined}>
              {visible.map((segment, j) => {
                const full = y(0) - y(segment.value)
                const top = base - full
                base = top
                // Leave a surface-coloured gap under every segment except the bottom one.
                const h = Math.max(0, full - (j > 0 ? GAP : 0))
                return <path key={segment.key} d={barPath(cx - barWidth / 2, top, barWidth, h, j === visible.length - 1 ? RADIUS : 0)} fill={segment.color} />
              })}
              {i % labelEvery === 0 && (
                <text className={styles.tick} x={cx} y={height - 6} textAnchor="middle"
                  style={highlightLast && i === data.length - 1 ? { fill: 'var(--ink)', fontWeight: 600 } : undefined}>
                  {column.label}
                </text>
              )}
              <rect className={styles.hit} x={cx - band / 2} y={PAD.top} width={band} height={height - PAD.top - PAD.bottom}
                onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} />
            </g>
          )
        })}
      </svg>
      {hover !== null && data[hover] && (
        <ChartTooltip
          x={Math.min(Math.max(PAD.left + band * hover + band / 2, 80), width - 80)}
          y={y(totals[hover])}
          title={data[hover].title ?? data[hover].label}
          rows={[
            ...data[hover].segments.filter(s => s.value > 0).map(s => ({ label: s.label, value: format(s.value), color: s.color })),
            ...(data[hover].segments.length > 1 ? [{ label: 'Total', value: format(totals[hover]) }] : []),
          ]}
        />
      )}
    </div>
  )
}

/** Bar rectangle with only its top corners rounded (data end), anchored flat on the baseline. */
function barPath(x, y, w, h, r) {
  if (h <= 0) return ''
  const radius = Math.min(r, h, w / 2)
  return `M${x},${y + h}V${y + radius}Q${x},${y} ${x + radius},${y}H${x + w - radius}Q${x + w},${y} ${x + w},${y + radius}V${y + h}Z`
}
