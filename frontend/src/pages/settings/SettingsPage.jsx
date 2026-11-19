import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { CheckCircle2, Database, Footprints, KeyRound, LockKeyhole, MapPin, Palette, RefreshCw, TriangleAlert, X } from 'lucide-react'
import { useCitySuggestions, useClearHome, useLiveHome, useSaveHome, useSavePreferences, useSettings, useStepsBackfill, useSync } from '../../api/hooks.js'
import { useMode } from '../../app/providers/ModeProvider.jsx'
import { useTheme } from '../../app/providers/ThemeProvider.jsx'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { Button, Card, CardHeader, ErrorState, Field, Pill, Segmented, Skeleton, inputClass } from '../../components/ui/index.jsx'
import { todayISO } from '../../lib/dates.js'
import { formatDate, formatKm, formatNumber, formatTimeAgo } from '../../lib/format.js'
import page from '../page.module.css'
import styles from './settings.module.css'

const STREAM_LABELS = { activities: 'Activities', wellness: 'Sleep · HRV · daily summary', vo2max: 'VO₂ max', steps: 'Lifetime steps' }

export default function SettingsPage() {
  const settings = useSettings()
  const { hash } = useLocation()
  useEffect(() => {
    if (hash && settings.data) document.getElementById(hash.slice(1))?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [hash, settings.data])

  return (
    <div className={page.page}>
      <header className={page.header}>
        <div>
          <div className={page.eyebrow}>Settings</div>
          <h2 className={page.title}>Make it yours.</h2>
          <p className={page.subtitle}>Connection, sync, your expedition start and how Signal looks.</p>
        </div>
      </header>
      {settings.isPending ? <Skeleton height={500} /> : settings.isError ? <ErrorState error={settings.error} onRetry={settings.refetch} /> : (
        <div className={page.grid2}>
          <div className={page.stackLg}>
            <ConnectionCard settings={settings.data} />
            <SyncCard settings={settings.data} />
          </div>
          <div className={page.stackLg}>
            <ExpeditionCard settings={settings.data} />
            <HomeCard live={settings.data.live_configured} />
            <AppearanceCard />
            <PrivacyCard settings={settings.data} />
          </div>
        </div>
      )}
    </div>
  )
}

function ConnectionCard({ settings }) {
  return (
    <Card>
      <CardHeader kicker="Garmin Connect" title="Connection" actions={settings.live_configured
        ? <Pill tone="good" dot="var(--status-good)"><CheckCircle2 size={11} /> Key configured</Pill>
        : <Pill dot="var(--status-warning)"><TriangleAlert size={11} /> Not connected</Pill>} />
      {settings.live_configured ? (
        <p className={page.small}>Your Personal API key lives only in <code>backend/.env</code>. Signal exchanges it for short-lived tokens on the backend; it never reaches this page.</p>
      ) : (
        <ol className={styles.steps}>
          <li>Create a Personal API key in Garmin Connect (web).</li>
          <li>Copy <code>backend/.env.example</code> to <code>backend/.env</code> and set <code>GARMIN_PERSONAL_API_KEY</code>.</li>
          <li>Restart the API, then press <b>Sync</b>. Garmin shows the key only once — store it safely.</li>
        </ol>
      )}
      <p className={page.note} style={{ marginTop: 12 }}><KeyRound size={14} /> Optional: set <code>APP_TIMEZONE</code> (e.g. <code>Asia/Kolkata</code>) so "today" matches your watch when running in Docker.</p>
    </Card>
  )
}

function SyncCard({ settings }) {
  const sync = useSync()
  const { setMode } = useMode()
  const { notify } = useToast()
  const [days, setDays] = useState(90)
  const run = full => sync.mutate(full ? { full: true, days } : {}, {
    onSuccess: r => { notify(`Synced ${r.activities} activities and ${r.daily_records} wellness days`); setMode('live') },
    onError: e => notify(e.message, 'error'),
  })
  const streams = ['activities', 'wellness', 'vo2max', 'steps'].map(name => settings.sync.find(s => s.stream === name) ?? { stream: name })

  return (
    <Card>
      <CardHeader kicker="Sync" title="Data streams" />
      <ul className={page.list}>
        {streams.map(s => (
          <li key={s.stream} className={styles.stream}>
            <span className={page.statusDot} style={{ background: s.last_error ? 'var(--status-critical)' : s.last_success_at ? 'var(--status-good)' : 'var(--line-strong)' }} aria-hidden="true" />
            <div style={{ flex: 1, minWidth: 0 }}>
              <b>{STREAM_LABELS[s.stream]}</b>
              <div className={page.muted}>
                {s.last_error ? <span className={styles.error}>{s.last_error}</span>
                  : s.last_success_at ? `Through ${formatDate(s.last_synced_date, { day: 'numeric', month: 'short', year: 'numeric' })} · ${formatTimeAgo(s.last_success_at)}`
                    : 'Never synced'}
              </div>
            </div>
          </li>
        ))}
      </ul>
      <div className={styles.syncActions}>
        <Button variant="primary" icon={RefreshCw} onClick={() => run(false)} disabled={!settings.live_configured || sync.isPending}>
          {sync.isPending ? 'Syncing…' : 'Sync new data'}
        </Button>
        <span className={page.muted}>or re-fetch</span>
        <Segmented label="Full resync window" value={days} onChange={setDays} options={[[30, '30d'], [90, '90d'], [365, '1y'], [730, '2y']]} />
        <Button onClick={() => run(true)} disabled={!settings.live_configured || sync.isPending}>Full resync</Button>
      </div>
      <p className={page.note} style={{ marginTop: 10 }}>Normal syncs only fetch what's new (with a 3-day overlap for late sleep and HRV data). A full resync re-downloads the chosen window.</p>
    </Card>
  )
}

function ExpeditionCard({ settings }) {
  const save = useSavePreferences()
  const backfill = useStepsBackfill()
  const { notify } = useToast()
  const [start, setStart] = useState(settings.journey_start_date ?? '')
  const [stride, setStride] = useState(settings.stride_length_cm ? String(settings.stride_length_cm) : '')
  const busy = save.isPending || backfill.isPending

  const submit = event => {
    event.preventDefault()
    save.mutate({ journey_start_date: start || null, stride_length_cm: stride ? Number(stride) : null }, {
      onSuccess: () => {
        if (!start || !settings.live_configured) {
          notify('Expedition settings saved')
          return
        }
        backfill.mutate(undefined, {
          onSuccess: r => notify(`Step history ready: ${formatNumber(r.coverage_days)} of ${formatNumber(r.total_days)} days`),
          onError: e => notify(e.message, 'error'),
        })
      },
      onError: e => notify(e.message, 'error'),
    })
  }

  return (
    <Card id="expedition">
      <CardHeader kicker="The Expedition" title="Your step journey" />
      <form className={page.stackLg} onSubmit={submit}>
        <p className={page.small}>Every step since this date counts toward your walk around the Earth. Saving fetches your daily step history from Garmin in small batches — the first run can take a minute.</p>
        <div className={styles.formRow}>
          <Field label="I started wearing my watch on">
            <input className={inputClass} type="date" min="2005-01-01" max={todayISO()} value={start} onChange={e => setStart(e.target.value)} />
          </Field>
          <Field label="Stride override (cm, optional)">
            <input className={inputClass} type="number" min="30" max="200" step="1" value={stride} placeholder="from your data" onChange={e => setStride(e.target.value)} />
          </Field>
        </div>
        <div className={page.row}>
          <Button type="submit" variant="primary" icon={Footprints} disabled={busy}>
            {backfill.isPending ? 'Fetching step history…' : save.isPending ? 'Saving…' : 'Save & build history'}
          </Button>
          {backfill.data && <span className={page.small}>{backfill.data.chunks_fetched} batches fetched, {backfill.data.chunks_skipped} already stored</span>}
        </div>
      </form>
    </Card>
  )
}

const LEVEL_LABELS = { city: 'City', state: 'State', country: 'Country' }

function HomeCard({ live }) {
  const home = useLiveHome()
  const save = useSaveHome()
  const clear = useClearHome()
  const { notify } = useToast()
  const [query, setQuery] = useState('')
  const [typed, setTyped] = useState('')
  const suggestions = useCitySuggestions(typed)
  const current = home.data?.home
  useEffect(() => {
    const timer = setTimeout(() => setTyped(query), 200)
    return () => clearTimeout(timer)
  }, [query])

  const submit = event => {
    event.preventDefault()
    save.mutate(query, {
      onSuccess: r => { setQuery(''); notify(`Home set to ${r.home.name}`) },
      onError: e => notify(e.message, 'error'),
    })
  }

  return (
    <Card id="home">
      <CardHeader kicker="The Expedition" title="Home city" actions={<MapPin size={16} />} />
      <div className={page.stackLg}>
        {current ? (
          <ul className={page.list}>
            <li><span style={{ flex: 1 }}><b>{current.name}</b></span><span className={page.muted}>{current.display_name}</span></li>
            {Object.entries(current.levels).filter(([, level]) => level).map(([key, level]) => (
              <li key={key}><span style={{ flex: 1 }}>{LEVEL_LABELS[key]} · {level.name}</span>
                <span className={page.muted}>{level.perimeter_m ? `${formatKm(level.perimeter_m, 0)} around` : 'no boundary'}</span></li>
            ))}
          </ul>
        ) : <p className={page.small}>Set where you live to turn your city, state and country boundaries into milestones, and to see which real cities you could have walked to from home.</p>}
        <form className={styles.homeForm} onSubmit={submit}>
          <Field label={current ? 'Change home city' : 'City or town'}>
            <input className={inputClass} value={query} minLength={2} maxLength={120} placeholder="Start typing, e.g. Bengaluru" list="home-city-options"
              autoComplete="off" onChange={e => setQuery(e.target.value)} disabled={!live && !current} />
            <datalist id="home-city-options">
              {(suggestions.data?.items ?? []).map(s => <option key={s.label} value={s.label} />)}
            </datalist>
          </Field>
          <Button type="submit" variant="primary" icon={MapPin} disabled={save.isPending || query.trim().length < 2}>
            {save.isPending ? 'Looking up…' : 'Look up'}
          </Button>
          {current && <Button icon={X} variant="ghost" disabled={clear.isPending} onClick={() => clear.mutate(undefined, { onSuccess: () => notify('Home city removed') })}>Remove</Button>}
        </form>
        <p className={page.note}>Only the name you type is sent, once, to OpenStreetMap Nominatim (three requests: city, state, country). The boundaries are stored locally. Suggestions come from a city list bundled with Signal (GeoNames, CC BY 4.0): every Indian town of 15,000+ people and larger cities worldwide. Boundary data © OpenStreetMap contributors, ODbL.</p>
      </div>
    </Card>
  )
}

function AppearanceCard() {
  const { preference, setPreference } = useTheme()
  return (
    <Card>
      <CardHeader kicker="Appearance" title="Theme" actions={<Palette size={16} />} />
      <Segmented label="Theme" value={preference} onChange={setPreference} options={[['light', 'Light'], ['dark', 'Dark'], ['system', 'System']]} />
    </Card>
  )
}

function PrivacyCard({ settings }) {
  return (
    <Card>
      <CardHeader kicker="Data & privacy" title="Where your data lives" actions={<LockKeyhole size={16} />} />
      <ul className={page.list}>
        <li><Database size={15} /><span style={{ flex: 1 }}>Local SQLite database</span><span className={page.muted}>backend/data</span></li>
        <li><span style={{ width: 15 }} /><span style={{ flex: 1 }}>Data range</span>
          <span className={page.muted}>{settings.data_range.first ? `${formatDate(settings.data_range.first, { month: 'short', year: 'numeric' })} – ${formatDate(settings.data_range.last, { month: 'short', year: 'numeric' })}` : 'empty'}</span></li>
        <li><span style={{ width: 15 }} /><span style={{ flex: 1 }}>Automatic backups before upgrades</span><span className={page.muted}>backend/data/backups</span></li>
        <li><span style={{ width: 15 }} /><span style={{ flex: 1 }}>Schema · normalizer</span><span className={page.muted}>v{settings.schema_version} · v{settings.normalizer_version ?? '—'}</span></li>
      </ul>
      <p className={page.note} style={{ marginTop: 10 }}>Owner names, profile IDs and device IDs are stripped from stored Garmin payloads. GPS coordinates stay in the local database and are never returned by the API. Signal v{settings.version}.</p>
    </Card>
  )
}
