import { useId } from 'react'
import { Mountain } from 'lucide-react'
import { Card, CardHeader, EmptyState } from '../../components/ui/index.jsx'
import { formatNumber } from '../../lib/format.js'
import page from '../page.module.css'
import styles from './expedition.module.css'

const EVEREST_M = 8848.86 // 2020 China–Nepal survey

/** Mountain silhouette that fills with the metres climbed toward the current Everest. */
export function EverestClimb({ everest }) {
  const id = useId().replace(/:/g, '')
  if (!everest.days_with_floors) {
    return <Card><CardHeader kicker="Vertical" title="Everest via stairs" /><EmptyState icon={Mountain} title="No floor data yet" /></Card>
  }
  const summits = Math.floor(everest.everests)
  const fill = everest.progress
  const W = 220
  const H = 120
  const level = H - fill * (H - 14)
  return (
    <Card>
      <CardHeader kicker="Vertical" title="Everest via stairs" />
      <div className={page.stack}>
        <svg viewBox={`0 0 ${W} ${H}`} width="100%" height={H} role="img"
          aria-label={`${formatNumber(everest.meters)} metres climbed; ${Math.round(fill * 100)}% of the way up Everest number ${summits + 1}`}>
          <defs>
            <clipPath id={`${id}-m`}><path d={`M0,${H} L70,40 L95,58 L135,14 L170,52 L190,40 L${W},${H} Z`} /></clipPath>
          </defs>
          <path d={`M0,${H} L70,40 L95,58 L135,14 L170,52 L190,40 L${W},${H} Z`} fill="var(--surface-sunken)" />
          <g clipPath={`url(#${id}-m)`}>
            <rect x="0" y={level} width={W} height={H} fill="var(--series-1)" opacity="0.85" className={styles.climbFill} />
            <path d={`M122,30 L135,14 L148,32 L140,28 L135,34 L129,28 Z`} fill="#fff" opacity="0.9" />
          </g>
          <line x1="0" x2={W} y1={level} y2={level} stroke="var(--ink)" strokeDasharray="3 3" opacity="0.5" />
          <g transform="translate(135 6)"><line x1="0" y1="0" x2="0" y2="10" stroke="var(--ink)" /><path d="M0,0 L9,3 L0,6Z" fill="var(--series-8)" /></g>
        </svg>
        <div className={page.between}>
          <span><b className="num">{formatNumber(everest.meters)} m</b> <span className={page.muted}>from {formatNumber(everest.floors)} floors</span></span>
          <span className={styles.summits}>{summits > 0 ? `×${summits} summits` : `${Math.round(fill * 100)}%`}</span>
        </div>
        <span className={page.muted}>{formatNumber(EVEREST_M - (everest.meters % EVEREST_M))} m to the {summits > 0 ? 'next ' : ''}summit · 1 floor ≈ 3 m</span>
      </div>
    </Card>
  )
}
