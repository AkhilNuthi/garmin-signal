import styles from './charts.module.css'

/**
 * 100% horizontal bar showing composition (sleep stages, HR zones) with gaps between parts.
 * @param {{ parts: { key: string, label: string, value: number, color: string }[], height?: number, ariaLabel: string, format?: (v: number) => string }} props
 */
export function ShareBar({ parts, height = 14, ariaLabel, format = v => String(v) }) {
  const total = parts.reduce((sum, p) => sum + (p.value || 0), 0)
  return (
    <div className={styles.hbar} style={{ height }} role="img" aria-label={ariaLabel}>
      {total > 0 && parts.filter(p => p.value > 0).map(p => (
        <span key={p.key} style={{ flexGrow: p.value, background: p.color }} title={`${p.label}: ${format(p.value)} (${Math.round((p.value / total) * 100)}%)`} />
      ))}
    </div>
  )
}
