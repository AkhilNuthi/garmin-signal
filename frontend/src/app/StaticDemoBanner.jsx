import { useEffect, useState } from 'react'
import { Info } from 'lucide-react'
import { DEMO_BLOCKED_EVENT, DEMO_NOTICE, INSTALL_URL } from '../api/demo.js'
import layout from './Layout.module.css'
import styles from './UpdateBanner.module.css'

/** Static demo site only: always says the data is made up, and pulses when an action is refused. */
export function StaticDemoBanner() {
  const [pulse, setPulse] = useState(0)
  useEffect(() => {
    const onBlocked = () => setPulse(n => n + 1)
    window.addEventListener(DEMO_BLOCKED_EVENT, onBlocked)
    return () => window.removeEventListener(DEMO_BLOCKED_EVENT, onBlocked)
  }, [])
  return (
    <div key={pulse} className={layout.banner} role="status" aria-live="polite" style={pulse ? { animation: 'signal-demo-pulse 0.6s 2' } : undefined}>
      <style>{'@keyframes signal-demo-pulse { 50% { filter: brightness(1.15); transform: scale(1.01) } }'}</style>
      <Info size={15} aria-hidden="true" />
      <span>
        {pulse > 0 && <b>That needs your own install. </b>}
        {DEMO_NOTICE} <a className={styles.link} href={INSTALL_URL} target="_blank" rel="noreferrer">How to install</a>.
      </span>
    </div>
  )
}
