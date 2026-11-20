import { useState } from 'react'
import { ArrowUpCircle, X } from 'lucide-react'
import { useUpdates } from '../api/hooks.js'
import { readPref, writePref } from '../lib/storage.js'
import layout from './Layout.module.css'
import styles from './UpdateBanner.module.css'

const DISMISSED_KEY = 'signal.updateDismissed'

/** "A new version is available", until dismissed for that version. */
export function UpdateBanner() {
  const updates = useUpdates()
  const [dismissed, setDismissed] = useState(() => readPref(DISMISSED_KEY))
  const update = updates.data
  if (!update?.available || dismissed === update.latest) return null
  const dismiss = () => {
    writePref(DISMISSED_KEY, update.latest)
    setDismissed(update.latest)
  }
  return (
    <div className={layout.banner} role="status">
      <ArrowUpCircle size={15} aria-hidden="true" />
      <span>
        <b>Signal {update.latest} is available</b> (you have {update.current}).
        {update.url && <> <a className={styles.link} href={update.url} target="_blank" rel="noreferrer">See what's new</a>.</>}
        {' '}To update, re-run the installer, or run <code className={styles.code}>docker compose pull && docker compose up -d</code> in the Signal folder.
        Your data is kept.
      </span>
      <button type="button" onClick={dismiss} aria-label={`Hide the notice for version ${update.latest}`}><X size={15} aria-hidden="true" /></button>
    </div>
  )
}
