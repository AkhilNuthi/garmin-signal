import { useId, useRef, useState } from 'react'
import { ArchiveRestore, Download, HardDriveDownload, Upload } from 'lucide-react'
import { useRestoreBackup, useSavePreferences, useSettings, useUpdates } from '../../api/hooks.js'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { Button, Card, CardHeader } from '../../components/ui/index.jsx'
import { formatDate } from '../../lib/format.js'
import page from '../page.module.css'
import styles from './BackupCard.module.css'

const LONG_DATE = { day: 'numeric', month: 'short', year: 'numeric' }

function downloadBackup() {
  // A plain link lets the browser stream the file straight to disk, however large it is.
  const link = document.createElement('a')
  link.href = '/api/backup'
  link.download = ''
  document.body.append(link)
  link.click()
  link.remove()
}

export default function BackupCard() {
  const restore = useRestoreBackup()
  const { notify } = useToast()
  const picker = useRef(null)
  const [file, setFile] = useState(null)
  const titleId = useId()
  const textId = useId()

  const choose = event => {
    setFile(event.target.files?.[0] ?? null)
    event.target.value = '' // picking the same file again should still open the dialog
  }
  const confirm = () => restore.mutate(file, {
    onSuccess: result => {
      setFile(null)
      const { first, last } = result.data_range
      notify(first ? `Backup restored: your data from ${formatDate(first, LONG_DATE)} to ${formatDate(last, LONG_DATE)}` : 'Backup restored')
    },
    onError: error => notify(error.message, 'error'),
  })

  return (
    <Card id="backup">
      <CardHeader kicker="Data & privacy" title="Backup & updates" actions={<HardDriveDownload size={16} />} />
      <div className={page.stackLg}>
        <p className={page.small}>Download a copy of everything Signal has stored: activities, sleep, steps, journal and settings. Keep it somewhere safe, or use it to move Signal to another computer. Your Garmin key is left out of the file, so you'll paste it again after restoring on a new computer.</p>
        <div className={page.row}>
          <Button variant="primary" icon={Download} onClick={() => { downloadBackup(); notify('Your backup is downloading') }}>Download backup</Button>
          <Button icon={Upload} onClick={() => picker.current?.click()} disabled={restore.isPending}>Restore from backup…</Button>
          <input ref={picker} type="file" accept=".sqlite3,.sqlite,.db" hidden onChange={choose} aria-label="Backup file to restore" />
        </div>
        {file && (
          <div className={styles.confirm} role="alertdialog" aria-labelledby={titleId} aria-describedby={textId}>
            <b id={titleId}><ArchiveRestore size={15} aria-hidden="true" /> Replace your data with this backup?</b>
            <p id={textId}>Everything Signal holds now will be replaced by the contents of <b>{file.name}</b>. Before anything changes,
              Signal saves a safety copy of your current data in its backups folder. Your Garmin connection stays as it is.</p>
            <div className={page.row}>
              <Button variant="primary" onClick={confirm} disabled={restore.isPending}>{restore.isPending ? 'Restoring…' : 'Replace my data'}</Button>
              <Button variant="ghost" onClick={() => setFile(null)} disabled={restore.isPending}>Cancel</Button>
            </div>
          </div>
        )}
        <UpdatesSetting />
      </div>
    </Card>
  )
}

function UpdatesSetting() {
  const settings = useSettings()
  const updates = useUpdates()
  const save = useSavePreferences()
  const { notify } = useToast()
  const enabled = settings.data?.check_updates ?? true
  const locked = settings.data?.locked?.check_updates
  const update = enabled ? updates.data : null
  const status = update?.available ? `Signal ${update.latest} is available — you have ${update.current}.`
    : update?.error ?? (update?.latest ? `You're up to date (Signal ${update.current}).` : null)
  const toggle = event => save.mutate({ check_updates: event.target.checked }, { onError: error => notify(error.message, 'error') })
  return (
    <div className={styles.updates}>
      <label className={page.row}>
        <input type="checkbox" checked={enabled} onChange={toggle} disabled={locked || save.isPending} />
        <b>Check for new versions of Signal</b>
      </label>
      {status && <p className={page.small}>{status}</p>}
      <p className={page.note}>About twice a day Signal asks GitLab, where Signal is published, for the newest version number. Nothing about you or your data is sent.
        {locked && ' This is set by SIGNAL_UPDATE_CHECK in the environment.'}</p>
    </div>
  )
}
