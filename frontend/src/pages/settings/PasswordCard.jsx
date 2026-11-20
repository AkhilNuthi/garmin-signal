import { useState } from 'react'
import { CheckCircle2, KeyRound, LockKeyhole, LockKeyholeOpen, LogOut } from 'lucide-react'
import { useAuthStatus, useLogout, useRemovePassword, useSetPassword } from '../../api/auth.js'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { Button, Card, CardHeader, Field, Pill, inputClass } from '../../components/ui/index.jsx'
import page from '../page.module.css'
import styles from './settings.module.css'

const MIN_LENGTH = 8

/** Optional password that keeps the dashboard private to whoever knows it. */
export function PasswordCard() {
  const status = useAuthStatus()
  const save = useSetPassword()
  const remove = useRemovePassword()
  const logout = useLogout()
  const { notify } = useToast()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const enabled = Boolean(status.data?.enabled)
  const busy = save.isPending || remove.isPending || logout.isPending
  const mismatch = confirm.length > 0 && confirm !== next
  const canSave = next.length >= MIN_LENGTH && next === confirm && (!enabled || current.length > 0)
  const reset = () => { setCurrent(''); setNext(''); setConfirm('') }
  const onError = error => notify(error.message, 'error')

  const submit = event => {
    event.preventDefault()
    save.mutate({ current, next }, { onSuccess: () => { reset(); notify(enabled ? 'Password changed. Other browsers need the new one.' : 'Password on. Signal will ask for it in new browsers.') }, onError })
  }
  const turnOff = () => remove.mutate(current, { onSuccess: () => { reset(); notify('Password turned off') }, onError })

  return (
    <Card id="password">
      <CardHeader kicker="Security" title="Password" actions={enabled
        ? <Pill tone="good" dot="var(--status-good)"><CheckCircle2 size={11} /> On</Pill>
        : <Pill><LockKeyholeOpen size={11} /> Off</Pill>} />
      <form className={page.stackLg} onSubmit={submit}>
        <p className={page.small}>{enabled
          ? 'Signal asks for this password whenever it is opened in a new browser. This browser stays signed in for 30 days.'
          : "Right now anyone who can open Signal — on this computer, or from your home network if you've made it reachable there — can see your health data. Add a password to keep it to yourself."}</p>
        {enabled && (
          <Field label="Current password">
            <input className={inputClass} type="password" value={current} autoComplete="current-password" onChange={e => setCurrent(e.target.value)} />
          </Field>
        )}
        <div className={styles.formRow}>
          <Field label={enabled ? 'New password' : 'Password'}>
            <input className={inputClass} type="password" value={next} minLength={MIN_LENGTH} autoComplete="new-password" onChange={e => setNext(e.target.value)} />
          </Field>
          <Field label="Type it again">
            <input className={inputClass} type="password" value={confirm} autoComplete="new-password" onChange={e => setConfirm(e.target.value)} />
          </Field>
        </div>
        {mismatch && <p className={`${page.small} ${styles.error}`}>The two passwords don't match yet.</p>}
        <div className={page.row}>
          <Button type="submit" variant="primary" icon={enabled ? KeyRound : LockKeyhole} disabled={busy || !canSave}>
            {save.isPending ? 'Saving…' : enabled ? 'Change password' : 'Turn on password'}
          </Button>
          {enabled && <Button variant="ghost" icon={LockKeyholeOpen} disabled={busy || !current} onClick={turnOff}>Turn off</Button>}
          {enabled && <Button variant="ghost" icon={LogOut} disabled={busy} onClick={() => logout.mutate(undefined, { onError })}>Sign out</Button>}
        </div>
        <p className={page.note}>
          Use at least {MIN_LENGTH} characters, and pick something new — not your Garmin password. Your data never leaves this computer either way.
          Forgot it? Add <code>SIGNAL_RESET_PASSWORD=1</code> to Signal's <code>.env</code> file, restart Signal once, then delete that line. The password is removed and your data is kept.
        </p>
      </form>
    </Card>
  )
}
