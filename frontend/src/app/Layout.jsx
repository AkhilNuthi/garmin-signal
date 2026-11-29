import { Suspense, useEffect, useRef } from 'react'
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Activity, LockKeyhole, Monitor, Moon, RefreshCw, Settings2, Sparkles, Sun } from 'lucide-react'
import { useSettings, useSync } from '../api/hooks.js'
import { formatTimeAgo } from '../lib/format.js'
import { Button, ErrorBoundary, Segmented, Skeleton } from '../components/ui/index.jsx'
import { useMode } from './providers/ModeProvider.jsx'
import { useTheme } from './providers/ThemeProvider.jsx'
import { useToast } from './providers/ToastProvider.jsx'
import { NAV_ITEMS } from './routes.jsx'
import { UpdateBanner } from './UpdateBanner.jsx'
import { StaticDemoBanner } from './StaticDemoBanner.jsx'
import { STATIC_DEMO } from '../api/demo.js'
import styles from './Layout.module.css'

const THEME_CYCLE = { light: 'dark', dark: 'system', system: 'light' }
const THEME_ICON = { light: Sun, dark: Moon, system: Monitor }

export function Layout() {
  const location = useLocation()
  const { ready, explicit } = useMode()
  const settings = useSettings()
  const current = NAV_ITEMS.find(item => location.pathname.startsWith(item.path)) ?? NAV_ITEMS.at(-1)
  useKeyboardNavigation()
  useEffect(() => {
    document.title = `${current.label} · Garmin Signal`
  }, [current.label])

  // First visit with nothing connected and no choice made yet: start with onboarding.
  if (settings.data && !settings.data.live_configured && !explicit) return <Navigate to="/welcome" replace />

  return (
    <div className={styles.shell}>
      <aside className={styles.sidebar} aria-label="Primary">
        <Brand />
        <nav className={styles.nav}>
          {NAV_ITEMS.filter(item => !item.secondary).map(item => <NavItem key={item.path} item={item} />)}
        </nav>
        <div className={styles.sidebarSpacer} />
        <nav className={styles.nav}>
          {NAV_ITEMS.filter(item => item.secondary).map(item => <NavItem key={item.path} item={item} />)}
        </nav>
        <div className={styles.privacy}>
          <LockKeyhole size={14} />
          <span><b>Private by design</b>Your Garmin data stays on this device.</span>
        </div>
      </aside>

      <div className={styles.main}>
        <TopBar title={current.label} />
        <DemoBanner />
        <UpdateBanner />
        <main className={styles.content} id="main">
          <ErrorBoundary key={location.pathname}>
            <Suspense fallback={<Skeleton height={420} />}>
              {/* Wait until the data mode is known so pages never fetch demo data first by mistake. */}
              {ready ? <Outlet /> : <Skeleton height={420} />}
            </Suspense>
          </ErrorBoundary>
        </main>
      </div>

      <nav className={styles.tabbar} aria-label="Primary">
        {NAV_ITEMS.filter(item => !item.secondary).map(item => (
          <NavLink key={item.path} to={item.path} className={({ isActive }) => `${styles.tab} ${isActive ? styles.tabActive : ''}`}>
            <item.icon size={19} aria-hidden="true" />
            <span>{item.short ?? item.label}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  )
}

function Brand() {
  return (
    <div className={styles.brand}>
      <span className={styles.brandMark}><Activity size={18} strokeWidth={2.6} /></span>
      <span>signal<span className={styles.brandDot}>.</span></span>
    </div>
  )
}

function NavItem({ item }) {
  return (
    <NavLink to={item.path} className={({ isActive }) => `${styles.navItem} ${isActive ? styles.navActive : ''}`}>
      <item.icon size={17} aria-hidden="true" />
      <span>{item.label}</span>
      <kbd className={styles.kbd} aria-hidden="true">g {item.key}</kbd>
    </NavLink>
  )
}

function TopBar({ title }) {
  const { mode, setMode } = useMode()
  const { preference, setPreference } = useTheme()
  const settings = useSettings()
  const sync = useSync()
  const { notify } = useToast()
  const navigate = useNavigate()
  const ThemeIcon = THEME_ICON[preference]
  const configured = settings.data?.live_configured
  const lastSync = settings.data?.sync?.map(s => s.last_success_at).filter(Boolean).sort().at(-1)

  const runSync = () => {
    if (!configured) {
      navigate('/welcome')
      return
    }
    sync.mutate({}, {
      onSuccess: result => {
        notify(`Synced ${result.activities} activities and ${result.daily_records} wellness days`)
        if (mode !== 'live') setMode('live')
      },
      onError: error => notify(error.message, 'error'),
    })
  }

  return (
    <header className={styles.topbar}>
      <div className={styles.topTitle}>
        <span className={styles.mobileBrand}><Brand /></span>
        <h1 className={styles.pageTitle}>{title}</h1>
      </div>
      <div className={styles.topActions}>
        <Segmented label="Data source" value={mode} onChange={setMode} options={[['demo', 'Demo'], ['live', 'My data']]} />
        {mode === 'live' && lastSync && <span className={styles.freshness} title={`Last successful sync ${lastSync}`}>Synced {formatTimeAgo(lastSync)}</span>}
        <Button variant="primary" size="small" icon={RefreshCw} onClick={runSync} disabled={sync.isPending}
          className={sync.isPending ? styles.syncing : undefined} title={configured ? 'Fetch new data from Garmin' : 'Set up your Garmin connection'}>
          <span className={styles.hideSmall}>{sync.isPending ? 'Syncing…' : configured ? 'Sync' : 'Connect'}</span>
        </Button>
        <Button iconOnly size="small" variant="ghost" icon={ThemeIcon} onClick={() => setPreference(THEME_CYCLE[preference])}
          aria-label={`Theme: ${preference}. Switch to ${THEME_CYCLE[preference]}`} title={`Theme: ${preference}`} />
        <NavLink to="/settings" className={styles.mobileSettings} aria-label="Settings"><Settings2 size={17} /></NavLink>
      </div>
    </header>
  )
}

function DemoBanner() {
  const { isDemo, setMode } = useMode()
  const settings = useSettings()
  const navigate = useNavigate()
  if (STATIC_DEMO) return <StaticDemoBanner />
  if (!isDemo) return null
  const configured = settings.data?.live_configured
  return (
    <div className={styles.banner}>
      <Sparkles size={15} aria-hidden="true" />
      <span><b>Demo athlete</b> — synthetic data. Your Garmin account is never touched here.</span>
      <button type="button" onClick={() => (configured ? setMode('live') : navigate('/welcome'))}>
        {configured ? 'Switch to my data' : 'Connect your Garmin'} →
      </button>
    </div>
  )
}

/** "g" then a page key jumps between pages (ignored while typing). */
function useKeyboardNavigation() {
  const navigate = useNavigate()
  const pending = useRef(0)
  useEffect(() => {
    const onKey = event => {
      const target = event.target
      if (event.metaKey || event.ctrlKey || event.altKey || target.closest?.('input, textarea, select, [contenteditable]')) return
      if (event.key === 'g') {
        pending.current = Date.now()
        return
      }
      if (Date.now() - pending.current < 1200) {
        const item = NAV_ITEMS.find(i => i.key === event.key)
        if (item) navigate(item.path)
        pending.current = 0
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [navigate])
}
