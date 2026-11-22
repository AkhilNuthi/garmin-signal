import { useState } from 'react'
import { linear, niceTicks } from '../../lib/scales.js'
import { useElementWidth } from './useChartFrame.js'
import styles from './charts.module.css'

const PAD = { top: 12, right: 12, bottom: 30, left: 44 }

/** Least-squares line through the points, for a visual trend only. */
function fit(points) {
  const n = points.length
  if (n < 3) return null
  const mx = points.reduce((s, p) => s + p.x, 0) / n
  const my = points.reduce((s, p) => s + p.y, 0) / n
  const sxx = points.reduce((s, p) => s + (p.x - mx) ** 2, 0)
  if (!sxx) return null
  const slope = points.reduce((s, p) => s + (p.x - mx) * (p.y - my), 0) / sxx
  return x => my + slope * (x - mx)
}

/**
 * Scatter plot with a simple trend line and hover labels.
 * @param {{ points: {x: number, y: number, label: string}[], xLabel: string, yLabel: string, ariaLabel: string,
 *   color?: string, height?: number, formatX?: (v: number) => string, formatY?: (v: number) => string }} props
 */
export function ScatterChart({ points, xLabel, yLabel, ariaLabel, color = 'var(--series-1)', height = 220,
  formatX = v => String(Math.round(v)), formatY = v => v.toFixed(2) }) {
  const [ref, width] = useElementWidth()
  const [hover, setHover] = useState(null)
  if (!points.length) return null
  const xs = points.map(p => p.x)
  const ys = points.map(p => p.y)
  const xTicks = niceTicks(Math.min(...xs), Math.max(...xs), 5)
  const yPad = (Math.max(...ys) - Math.min(...ys)) * 0.1 || 0.05
  const yTicks = niceTicks(Math.min(...ys) - yPad, Math.max(...ys) + yPad, 4)
  const x = linear([xTicks[0], xTicks.at(-1)], [PAD.left, width - PAD.right])
  const y = linear([yTicks[0], yTicks.at(-1)], [height - PAD.bottom, PAD.top])
  const trend = fit(points)
  const shown = hover != null ? points[hover] : null
  return (
    <div className={styles.frame} ref={ref}>
      <svg className={styles.svg} width={width} height={height} role="img" aria-label={ariaLabel}>
        {yTicks.map(t => (
          <g key={`y${t}`}>
            <line className={styles.grid} x1={PAD.left} x2={width - PAD.right} y1={y(t)} y2={y(t)} />
            <text className={styles.tick} x={PAD.left - 8} y={y(t)} dy="0.32em" textAnchor="end">{formatY(t)}</text>
          </g>
        ))}
        {xTicks.map(t => <text key={`x${t}`} className={styles.tick} x={x(t)} y={height - 14} textAnchor="middle">{formatX(t)}</text>)}
        <text className={styles.tick} x={width - PAD.right} y={height - 2} textAnchor="end">{xLabel}</text>
        <text className={styles.tick} x={4} y={PAD.top - 2}>{yLabel}</text>
        {trend && (
          <line x1={x(xTicks[0])} x2={x(xTicks.at(-1))} y1={y(trend(xTicks[0]))} y2={y(trend(xTicks.at(-1)))}
            stroke="var(--ink-2)" strokeWidth="1.5" strokeDasharray="5 4" />
        )}
        {points.map((p, i) => (
          <circle key={i} cx={x(p.x)} cy={y(p.y)} r={hover === i ? 5 : 3.5} fill={color} fillOpacity={hover === i ? 1 : 0.7}
            stroke="var(--surface)" strokeWidth="1" onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <title>{p.label}</title>
          </circle>
        ))}
      </svg>
      {shown && <div className={styles.legend} aria-live="polite"><span>{shown.label}</span></div>}
    </div>
  )
}
