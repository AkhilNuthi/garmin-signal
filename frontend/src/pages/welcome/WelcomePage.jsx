import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Activity, ArrowRight, CheckCircle2, Eye, EyeOff, ExternalLink, KeyRound, LoaderCircle, LockKeyhole, Sparkles } from 'lucide-react'
import { useConnect, useSavePreferences, useSettings, useStartSync, useSyncProgress } from '../../api/hooks.js'
import { useMode } from '../../app/providers/ModeProvider.jsx'
import { Button, Field, ProgressBar, inputClass } from '../../components/ui/index.jsx'
import { browserTimezone, timezoneOptions } from '../../lib/timezones.js'
import { todayISO } from '../../lib/dates.js'
import styles from './welcome.module.css'

const STEPS = ['Connect', 'About you', 'First sync']
/** The first sync fetches up to two years so trends and the expedition start full. */
const FIRST_SYNC_DAYS = 730

export default function WelcomePage() {
  const settings = useSettings()
  const [step, setStep] = useState('intro')
  useEffect(() => {
    document.title = 'Welcome · Garmin Signal'
  }, [])
  // A key set by the environment (or entered earlier) skips straight past the key step.
  const connected = settings.data?.live_configured
  const current = step === 'key' && connected ? 'about' : step

  return (
    <div className={styles.shell}>
      <div className={styles.panel}>
        <div className={styles.brand}><span className={styles.brandMark}><Activity size={18} strokeWidth={2.6} /></span>signal<span className={styles.brandDot}>.</span></div>
        {current !== 'intro' && <StepDots active={['key', 'about', 'sync'].indexOf(current)} />}
        {current === 'intro' && <Intro onConnect={() => setStep('key')} />}
        {current === 'key' && <KeyStep onDone={() => setStep('about')} />}
        {current === 'about' && settings.data && <AboutStep settings={settings.data} onDone={() => setStep('sync')} />}
        {current === 'sync' && settings.data && <SyncStep settings={settings.data} />}
      </div>
    </div>
  )
}

function StepDots({ active }) {
  return (
    <ol className={styles.dots} aria-label="Setup progress">
      {STEPS.map((label, i) => (
        <li key={label} className={i < active ? styles.dotDone : i === active ? styles.dotActive : undefined} aria-current={i === active ? 'step' : undefined}>
          <span>{i < active ? <CheckCircle2 size={14} /> : i + 1}</span>{label}
        </li>
      ))}
    </ol>
  )
}

function Intro({ onConnect }) {
  const { setMode } = useMode()
  const navigate = useNavigate()
  return (
    <div className={styles.body}>
      <h1 className={styles.title}>Your Garmin data, finally readable.</h1>
      <p className={styles.lead}>Signal turns what your watch records into a daily journal, training trends, recovery guidance and a walk around the Earth. Setup takes about five minutes.</p>
      <ul className={styles.promises}>
        <li><LockKeyhole size={16} /><span><b>Stays on this computer.</b> Your data is stored here and is never uploaded anywhere.</span></li>
        <li><KeyRound size={16} /><span><b>Read-only.</b> Signal only reads from Garmin and never changes your account.</span></li>
      </ul>
      <div className={styles.actions}>
        <Button variant="primary" icon={ArrowRight} onClick={onConnect}>Connect my Garmin</Button>
        <Button variant="ghost" icon={Sparkles} onClick={() => { setMode('demo'); navigate('/today') }}>Look around with demo data first</Button>
      </div>
    </div>
  )
}

function KeyStep({ onDone }) {
  const connect = useConnect()
  const [key, setKey] = useState('')
  const [visible, setVisible] = useState(false)
  const submit = event => {
    event.preventDefault()
    connect.mutate(key.trim(), { onSuccess: onDone })
  }
  return (
    <form className={styles.body} onSubmit={submit}>
      <h1 className={styles.title}>Connect your Garmin account</h1>
      <p className={styles.lead}>Signal connects with a <b>Personal API key</b> from your Garmin Connect account. It works like a read-only password for your own data.</p>
      <ol className={styles.howto}>
        <li>Open <a href="https://connect.garmin.com/app/settings/personalApiToken" target="_blank" rel="noreferrer">Garmin Connect → Settings → Personal API Token <ExternalLink size={12} /></a> and sign in with the account your watch uses.</li>
        <li>Create a new <b>Personal API key</b>.</li>
        <li>Copy the key and paste it below. Garmin shows it only once, so keep a copy somewhere safe, such as a password manager.</li>
      </ol>
      <Field label="Personal API key">
        <div className={styles.keyRow}>
          <input className={inputClass} type={visible ? 'text' : 'password'} value={key} onChange={e => setKey(e.target.value)}
            autoComplete="off" spellCheck={false} placeholder="Paste your key" autoFocus required minLength={8} />
          <Button iconOnly variant="ghost" icon={visible ? EyeOff : Eye} onClick={() => setVisible(v => !v)} aria-label={visible ? 'Hide key' : 'Show key'} />
        </div>
      </Field>
      {connect.isError && <p className={styles.error} role="alert">{connect.error.message}</p>}
      <div className={styles.actions}>
        <Button type="submit" variant="primary" icon={connect.isPending ? LoaderCircle : ArrowRight} disabled={connect.isPending || key.trim().length < 8}
          className={connect.isPending ? styles.spin : undefined}>
          {connect.isPending ? 'Checking with Garmin…' : 'Connect'}
        </Button>
      </div>
      <p className={styles.fine}>The key is checked with Garmin, then kept only in Signal's local database. It is never shown again or sent anywhere except Garmin.</p>
    </form>
  )
}

function AboutStep({ settings, onDone }) {
  const save = useSavePreferences()
  const [timezone, setTimezone] = useState(settings.timezone || browserTimezone())
  const [syncAt, setSyncAt] = useState(settings.sync_daily_at === 'off' ? '06:00' : settings.sync_daily_at)
  const [start, setStart] = useState(settings.journey_start_date ?? '')
  const submit = event => {
    event.preventDefault()
    const patch = { journey_start_date: start || null }
    if (!settings.locked.timezone) patch.timezone = timezone || null
    if (!settings.locked.sync_daily_at) patch.sync_daily_at = syncAt
    save.mutate(patch, { onSuccess: onDone })
  }
  return (
    <form className={styles.body} onSubmit={submit}>
      <h1 className={styles.title}>A few details</h1>
      <p className={styles.lead}>These help Signal line up "today" with your watch and keep your data fresh.</p>
      <Field label="Your timezone">
        <select className={inputClass} value={timezone} onChange={e => setTimezone(e.target.value)} disabled={settings.locked.timezone}>
          {timezoneOptions(timezone).map(tz => <option key={tz} value={tz}>{tz.replaceAll('_', ' ')}</option>)}
        </select>
      </Field>
      <Field label="Fetch new data every day at">
        <input className={inputClass} type="time" value={syncAt} onChange={e => setSyncAt(e.target.value)} required disabled={settings.locked.sync_daily_at} />
      </Field>
      <Field label="When did you start wearing a Garmin? (optional)">
        <input className={inputClass} type="date" min="2005-01-01" max={todayISO()} value={start} onChange={e => setStart(e.target.value)} />
      </Field>
      <p className={styles.fine}>Every step since that date counts toward your walk around the Earth. Leave it blank and add it later in Settings. Automatic syncs only run while Signal is running.</p>
      {save.isError && <p className={styles.error} role="alert">{save.error.message}</p>}
      <div className={styles.actions}>
        <Button type="submit" variant="primary" icon={ArrowRight} disabled={save.isPending}>{save.isPending ? 'Saving…' : 'Continue'}</Button>
      </div>
    </form>
  )
}

const STAGE_LABELS = {
  activities: 'Activities',
  wellness: 'Sleep, HRV and daily summaries',
  vo2max: 'VO₂ max',
  tracks: 'GPS routes',
  steps: 'Lifetime step history',
}

function SyncStep({ settings }) {
  const start = useStartSync()
  const progress = useSyncProgress(start.isSuccess)
  const { setMode } = useMode()
  const navigate = useNavigate()
  const started = useRef(false)
  const run = () => start.mutate({ full: true, days: FIRST_SYNC_DAYS, steps: Boolean(settings.journey_start_date) })
  useEffect(() => {
    if (started.current) return // StrictMode runs effects twice in development
    started.current = true
    run()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps -- start once on arrival

  const state = progress.data
  const finished = start.isSuccess && state && !state.running
  const error = start.error?.message ?? (finished ? state.error : null)
  const done = finished && !state.error
  const stages = state?.stages ?? []
  const total = stages.reduce((sum, s) => sum + s.total, 0)
  const overall = total ? stages.reduce((sum, s) => sum + s.done, 0) / total : 0
  const finish = () => { setMode('live'); navigate('/today') }

  return (
    <div className={styles.body}>
      <h1 className={styles.title}>{done ? 'All set.' : error ? 'The first sync stopped' : 'Fetching your history…'}</h1>
      <p className={styles.lead}>{done ? 'Your dashboard is ready. New data arrives every day while Signal runs, or press Sync any time.'
        : error ? 'Anything fetched so far is kept. Try again now, or continue and sync later from the top bar.'
          : 'Signal is downloading up to two years of activities, sleep, HRV and steps from Garmin. This can take a few minutes. You can keep exploring while it runs.'}</p>
      {!done && !error && <ProgressBar value={overall} label="Overall sync progress" height={10} />}
      <ul className={styles.tasks}>
        {stages.map(s => (
          <Task key={s.name} label={STAGE_LABELS[s.name] ?? s.name}
            state={s.done >= s.total ? 'done' : state.running ? 'busy' : 'error'}
            detail={s.total > 1 ? `${s.done} of ${s.total} batches` : null} />
        ))}
        {done && state.result?.sync && <li className={styles.task_done}><CheckCircle2 size={16} aria-hidden="true" />
          <span><b>{state.result.sync.activities} activities · {state.result.sync.daily_records} days of wellness data</b>
            {state.result.steps && <small>{state.result.steps.coverage_days} days of steps</small>}</span></li>}
      </ul>
      {error && <p className={styles.error} role="alert">{error}</p>}
      <div className={styles.actions}>
        {error && <Button variant="primary" onClick={() => { start.reset(); run() }}>Try again</Button>}
        <Button variant={done ? 'primary' : 'ghost'} icon={ArrowRight} onClick={finish}>
          {done ? 'Open my dashboard' : 'Continue while it syncs'}
        </Button>
      </div>
    </div>
  )
}

function Task({ label, state, detail }) {
  const Icon = state === 'done' ? CheckCircle2 : LoaderCircle
  return (
    <li className={styles[`task_${state}`]}>
      <Icon size={16} className={state === 'busy' ? styles.spinIcon : undefined} aria-hidden="true" />
      <span><b>{label}</b>{detail && <small>{detail}</small>}</span>
    </li>
  )
}
