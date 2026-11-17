import styles from './charts.module.css'

/** Hover card positioned in the chart frame's coordinate space. */
export function ChartTooltip({ x, y, title, rows }) {
  return (
    <div className={styles.tooltip} style={{ left: x, top: y }} role="presentation">
      {title && <div className={styles.tooltipTitle}>{title}</div>}
      {rows.map(row => (
        <div className={styles.tooltipRow} key={row.label}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            {row.color && <i className={styles.swatch} style={{ background: row.color }} />}
            {row.label}
          </span>
          <b>{row.value}</b>
        </div>
      ))}
    </div>
  )
}

export function Legend({ items }) {
  return (
    <div className={styles.legend}>
      {items.map(item => (
        <span key={item.label}>
          <i className={styles.swatch} style={{ background: item.color, ...(item.line ? { height: 2, width: 12 } : {}) }} />
          {item.label}
        </span>
      ))}
    </div>
  )
}
