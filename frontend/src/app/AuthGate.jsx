import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Activity, Eye, EyeOff, LoaderCircle, LogIn } from 'lucide-react'
import { AUTH_KEY, useAuthStatus, useLogin } from '../api/auth.js'
import { AUTH_REQUIRED_EVENT } from '../api/client.js'
import { Button, Field, inputClass } from '../components/ui/index.jsx'
import styles from '../pages/welcome/welcome.module.css'

/**
 * Renders the app only when it may load data: no password is set, or this browser is signed in.
 * Waits for the status first so a locked app never flashes a page of 401 errors.
 */
export function AuthGate({ children }) {
  const status = useAuthStatus()
  const queryClient = useQueryClient()
  useEffect(() => {
    const lock = () => queryClient.setQueryData(AUTH_KEY, { enabled: true, authenticated: false })
    window.addEventListener(AUTH_REQUIRED_EVENT, lock)
    return () => window.removeEventListener(AUTH_REQUIRED_EVENT, lock)
  }, [queryClient])

  if (status.isPending) return null
  // If the status can't be read (backend down), let the app show its own errors.
  if (status.data?.enabled && !status.data.authenticated) return <LockScreen />
  return children
}

function LockScreen() {
  const login = useLogin()
  const [password, setPassword] = useState('')
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    document.title = 'Locked · Garmin Signal'
  }, [])
  const submit = event => {
    event.preventDefault()
    login.mutate(password, { onError: () => setPassword('') })
  }
  const rateLimited = login.error?.status === 429

  return (
    <div className={styles.shell}>
      <form className={styles.panel} onSubmit={submit}>
        <div className={styles.brand}><span className={styles.brandMark}><Activity size={18} strokeWidth={2.6} /></span>signal<span className={styles.brandDot}>.</span></div>
        <div className={styles.body}>
          <h1 className={styles.title}>Signal is locked</h1>
          <p className={styles.lead}>Enter the password for this dashboard to see your Garmin data.</p>
          <Field label="Password">
            <div className={styles.keyRow}>
              <input className={inputClass} type={visible ? 'text' : 'password'} value={password} onChange={e => setPassword(e.target.value)}
                autoComplete="current-password" autoFocus required />
              <Button iconOnly variant="ghost" icon={visible ? EyeOff : Eye} onClick={() => setVisible(v => !v)} aria-label={visible ? 'Hide password' : 'Show password'} />
            </div>
          </Field>
          {login.isError && (
            <p className={styles.error} role="alert">
              {rateLimited ? `${login.error.message} This pause protects your data from guessing.` : login.error.message}
            </p>
          )}
          <div className={styles.actions}>
            <Button type="submit" variant="primary" icon={login.isPending ? LoaderCircle : LogIn} disabled={login.isPending || !password}
              className={login.isPending ? styles.spin : undefined}>
              {login.isPending ? 'Signing in…' : 'Sign in'}
            </Button>
          </div>
          <p className={styles.fine}>
            Forgot it? On the computer that runs Signal, add <code>SIGNAL_RESET_PASSWORD=1</code> to its <code>.env</code> file and restart Signal once.
            That turns the password off and keeps all your data. Then delete the line again.
          </p>
        </div>
      </form>
    </div>
  )
}
