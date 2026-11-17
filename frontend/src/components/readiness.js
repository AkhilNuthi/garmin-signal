import { CircleAlert, CircleCheck, CircleDot } from 'lucide-react'

/** Readiness labels map onto reserved status colours, always shown with icon + text. */
export const READINESS_TONE = {
  Ready: { color: 'var(--status-good)', icon: CircleCheck, tone: 'good' },
  Steady: { color: 'var(--status-warning)', icon: CircleDot, tone: 'warn' },
  'Go easy': { color: 'var(--status-serious)', icon: CircleAlert, tone: 'bad' },
}

export const ACWR_TONE = {
  low: { color: 'var(--status-warning)', label: 'Below usual' },
  optimal: { color: 'var(--status-good)', label: 'In range' },
  building: { color: 'var(--status-serious)', label: 'Building fast' },
  spike: { color: 'var(--status-critical)', label: 'Spike' },
}

export const SLEEP_STAGES = [
  { key: 'deep', label: 'Deep', color: 'var(--stage-deep)' },
  { key: 'light', label: 'Light', color: 'var(--stage-light)' },
  { key: 'rem', label: 'REM', color: 'var(--stage-rem)' },
  { key: 'awake', label: 'Awake', color: 'var(--stage-awake)' },
]

export const ZONES = [1, 2, 3, 4, 5].map(n => ({ key: `z${n}`, label: `Zone ${n}`, color: `var(--zone-${n})` }))
