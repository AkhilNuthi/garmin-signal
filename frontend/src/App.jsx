import { useEffect, useMemo, useState } from 'react'
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, BadgeCheck, Bike, CalendarDays,
  Check, ChevronDown, CircleHelp, Clock3, CloudSun, Dumbbell, ExternalLink, Footprints,
  Heart, HeartPulse, Info, LockKeyhole, Moon, Plus, RefreshCw, Search, Settings2,
  ScrollText, ShieldCheck, Sparkles, Target, TrendingUp, Trophy, Waves, X,
} from 'lucide-react'

const api = async (path, options = {}) => {
  const response = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...options })
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    const requestId = response.headers.get('X-Request-ID')
    throw new Error([body.detail || 'Something went wrong.', requestId && `Request ID ${requestId}`].filter(Boolean).join(' · '))
  }
  return body
}

const ICONS = { Run: Footprints, Badminton: Activity, Football: Waves, Ride: Bike, Walk: Footprints, Hike: Footprints, Strength: Dumbbell, Cardio: HeartPulse, Racquet: Activity }
const COLORS = { Run: '#d4fa45', Badminton: '#f3a67a', Football: '#9b8cf7', Ride: '#78bdc4', Walk: '#a9b787', Hike: '#b38c71', Strength: '#e6ce73', Cardio: '#df8c9a', Racquet: '#9b8cf7' }

function App() {
  const [mode, setMode] = useState('demo')
  const [days, setDays] = useState(90)
  const [sport, setSport] = useState('All sports')
  const [dashboard, setDashboard] = useState(null)
  const [activities, setActivities] = useState([])
  const [results, setResults] = useState([])
  const [settings, setSettings] = useState({ live_configured: false, garmin_10k_minutes: null })
  const [loading, setLoading] = useState(true)
  const [syncing, setSyncing] = useState(false)
  const [error, setError] = useState('')
  const [toast, setToast] = useState('')
  const [drawer, setDrawer] = useState('')
  const [search, setSearch] = useState('')
  const [garminTime, setGarminTime] = useState('')
  const [showEvidence, setShowEvidence] = useState(false)

  async function load(targetMode = mode) {
    setLoading(true); setError('')
    try {
      const [d, a, r, s] = await Promise.all([
        api(`/api/dashboard?mode=${targetMode}&days=${days}`),
        api(`/api/activities?mode=${targetMode}&days=${days}`),
        api(`/api/results?mode=${targetMode}`), api('/api/settings'),
      ])
      setDashboard(d); setActivities(a); setResults(r); setSettings(s)
      setGarminTime(s.garmin_10k_minutes ?? (mode === 'demo' ? 53 : ''))
    } catch (e) { setError(e.message) } finally { setLoading(false) }
  }

  useEffect(() => { load() }, [mode, days])
  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => setToast(''), 3200)
    return () => clearTimeout(timer)
  }, [toast])

  async function syncGarmin() {
    setSyncing(true); setError('')
    try {
      const result = await api('/api/sync', { method: 'POST', body: JSON.stringify({ days }) })
      setToast(`Synced ${result.activities} activities and ${result.daily_records} wellness days`)
      await load('live'); setMode('live')
    } catch (e) { setError(e.message); setToast('Sync could not complete') } finally { setSyncing(false) }
  }

  async function saveGarminTime() {
    try {
      await api('/api/preferences', { method: 'PUT', body: JSON.stringify({ garmin_10k_minutes: garminTime ? Number(garminTime) : null }) })
      setToast('Garmin comparison saved'); setDrawer('')
      await load()
    } catch (e) { setError(e.message) }
  }

  async function addResult(payload) {
    try {
      await api('/api/results?mode=live', { method: 'POST', body: JSON.stringify(payload) })
      setToast('Race result added'); setDrawer(''); await load()
    } catch (e) { setError(e.message) }
  }

  const visibleActivities = useMemo(() => {
    const q = search.trim().toLowerCase()
    return activities.filter(a => (sport === 'All sports' || a.sport === sport) && (!q || `${a.name} ${a.sport}`.toLowerCase().includes(q)))
  }, [activities, sport, search])

  const latestDay = activities[0]?.start_date
  const greeting = new Intl.DateTimeFormat('en', { weekday: 'long', month: 'long', day: 'numeric' }).format(new Date())

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark"><Activity size={20} strokeWidth={2.6} /></div><span>signal<span className="brand-dot">.</span></span></div>
      <div className="side-caption">WORKSPACE</div>
      <nav className="main-nav">
        <a className="nav-item active"><div className="nav-rail"/><Activity size={17}/><span>Overview</span><span className="nav-shortcut">⌘ 1</span></a>
        <a className="nav-item" onClick={() => document.getElementById('activity-section')?.scrollIntoView({ behavior: 'smooth' })}><Footprints size={17}/><span>Activities</span></a>
        <a className="nav-item" onClick={() => document.getElementById('recovery-section')?.scrollIntoView({ behavior: 'smooth' })}><HeartPulse size={17}/><span>Recovery</span></a>
      </nav>
      <div className="side-caption side-caption-spaced">YOUR SPORTS <button className="tiny-icon" title="Sports are discovered from your activity history"><Plus size={14}/></button></div>
      <div className="sport-nav">
        {['Run', 'Badminton', 'Football', 'Ride'].map(name => { const Icon = ICONS[name]; return <button key={name} onClick={() => { setSport(sport === name ? 'All sports' : name); document.getElementById('activity-section')?.scrollIntoView({ behavior: 'smooth' }) }} className={`sport-link ${sport === name ? 'sport-selected' : ''}`}><i style={{ background: COLORS[name] }}/><Icon size={15}/><span>{name}</span></button> })}
      </div>
      <div className="sidebar-spacer"/>
      <div className="sidebar-sync"><div className="sync-icon"><ShieldCheck size={17}/></div><div><b>Your data stays yours</b><span>Private · Saved on this device</span></div></div>
      <button className="profile" onClick={() => setDrawer('settings')}><div className="avatar">A</div><div className="profile-text"><b>Athlete</b><span>Personal workspace</span></div><Settings2 size={16} className="profile-settings"/></button>
      <div className="sidebar-foot">GARMIN SIGNAL <span>v0.1.0</span></div>
    </aside>

    <main className="main-content">
      <header className="topbar"><div className="breadcrumb">Workspace <span>/</span> <b>Overview</b></div><div className="top-actions">
        <div className="mode-control"><button className={`mode-option ${mode === 'demo' ? 'selected' : ''}`} onClick={() => { setMode('demo'); setSport('All sports') }}>Demo</button><button className={`mode-option ${mode === 'live' ? 'selected' : ''}`} onClick={() => { setMode('live'); setSport('All sports') }}>My data</button></div>
        <button className="icon-button" title="Application logs" aria-label="Application logs" onClick={() => setDrawer('logs')}><ScrollText size={16}/></button>
        <button className="icon-button" title="About Signal" onClick={() => setDrawer('about')}><CircleHelp size={17}/></button>
        <button className="connect-btn" onClick={() => settings.live_configured ? syncGarmin() : setDrawer('connect')} disabled={syncing || mode === 'demo'} title={!settings.live_configured ? 'Show setup steps' : ''}><RefreshCw size={15} className={syncing ? 'spin' : ''}/>{syncing ? 'Syncing' : settings.live_configured ? 'Sync Garmin' : 'Setup Garmin'}</button>
      </div></header>
      <div className="content-wrap">
        <div className="greeting-row"><div><div className="eyebrow">{greeting.toUpperCase()} <span className="eyebrow-dot"/></div><h1>Training, with<br className="mobile-break"/> the full picture.</h1><p className="subhead">Your training makes more sense when every sport is in the picture.</p></div><div className="greeting-side"><div className="sync-status"><span className={`status-light ${mode === 'demo' ? 'demo-light' : ''}`}/>{mode === 'demo' ? 'Synthetic demo data' : latestDay ? `Last activity · ${formatDate(latestDay)}` : 'No Garmin data synced'}</div><button className="date-select" onClick={() => setDays(days === 30 ? 90 : days === 90 ? 365 : 30)}><CalendarDays size={15}/>{days === 30 ? 'Last 30 days' : days === 365 ? 'Last year' : 'Last 90 days'}<ChevronDown size={14}/></button></div></div>
        {error && <div className="error-banner"><Info size={16}/><span>{error}</span><button onClick={() => setError('')}><X size={15}/></button></div>}
        {mode === 'demo' && <div className="demo-banner"><Sparkles size={15}/><span><b>Demo workspace</b> — synthetic athlete data. Your Garmin account is never touched here.</span><button onClick={() => settings.live_configured ? setMode('live') : setDrawer('connect')}>Connect your Garmin <ArrowRight size={13}/></button></div>}
        {loading ? <div className="loading-state"><div className="loader"/><span>Reading your training picture…</span></div> : dashboard && <>
          <section className="metric-grid">
            <MetricCard label="Training hours" value={dashboard.training_hours.toFixed(1)} unit="hrs" delta="Across every sport" icon={<Clock3 size={17}/>} tone="lime" footer={`${dashboard.activity_count} sessions logged`} />
            <MetricCard label="Run volume" value={dashboard.run_distance_km.toFixed(1)} unit="km" delta="Run-specific" icon={<Footprints size={17}/>} tone="blue" footer={`Last ${days === 365 ? 'year' : `${days} days`}`} />
            <MetricCard label="Recovery trend" value={trendValue(dashboard.recovery)} unit="" delta={trendLabel(dashboard.recovery)} icon={<HeartPulse size={17}/>} tone="peach" footer="HRV · sleep · resting HR" />
            <MetricCard label="10K outlook" value={dashboard.forecast.available ? formatTime(dashboard.forecast.estimate_seconds) : '—'} unit="" delta={dashboard.forecast.confidence} icon={<Target size={17}/>} tone="violet" footer={dashboard.forecast.available ? `${dashboard.forecast.evidence_count} evidence points` : 'Needs more run history'} />
          </section>

          <section className="primary-grid">
            <div className="panel volume-panel">
              <div className="panel-heading"><div><div className="section-kicker">THE BIG PICTURE</div><h2>Training rhythm</h2></div><button className="text-action" onClick={() => document.getElementById('activity-section')?.scrollIntoView({ behavior: 'smooth' })}>Activity log <ArrowRight size={14}/></button></div>
              <div className="chart-summary"><div><span className="chart-main-number">{dashboard.activity_count}</span><span className="chart-summary-label"> sessions</span></div><div className="chart-legend">{topSports(dashboard.sports).map(([name, color]) => <span key={name}><i style={{ background: color }}/>{name}</span>)}</div></div>
              <VolumeChart data={dashboard.weekly} activities={activities}/>
              <div className="chart-axis"><span>{dashboard.weekly[0] ? shortDate(dashboard.weekly[0].week) : '—'}</span><span>Weekly activity hours</span><span>{dashboard.weekly.at(-1) ? shortDate(dashboard.weekly.at(-1).week) : '—'}</span></div>
            </div>
            <div className="panel sport-panel">
              <div className="panel-heading"><div><div className="section-kicker">HOW YOU MOVE</div><h2>Sport mix</h2></div><button className="plain-icon" title="Donut shows activity time. HR load index is duration × (average HR − 60) / 100; a broad comparison proxy, not Garmin training load."><Info size={15}/></button></div>
              <SportMix sports={dashboard.sports}/>
              <div className="sport-insight"><div className="insight-star"><Sparkles size={14}/></div><div><b>{mixInsight(dashboard.sports)}</b><span>Heart-rate load can miss bursts, change of direction and muscular demand. Add RPE in the activity log for context.</span></div></div>
            </div>
          </section>

          <section className="secondary-grid" id="recovery-section">
            <div className="panel recovery-panel">
              <div className="panel-heading"><div><div className="section-kicker">RECOVERY, IN CONTEXT</div><h2>How you’re absorbing training</h2></div><div className="recovery-controls"><span><i className="dot-h"/>HRV</span><span><i className="dot-s"/>Sleep</span></div></div>
              <RecoveryChart data={dashboard.recovery}/>
              <div className="recovery-foot"><span><Moon size={14}/> Sleep and HRV often move with life outside training too.</span><button className="text-action" onClick={() => setDrawer('about')}>How to read this <ArrowRight size={13}/></button></div>
            </div>
            <div className="panel forecast-panel">
              <div className="panel-heading"><div><div className="section-kicker">RUN-SPECIFIC SIGNAL</div><h2>10K reality check</h2></div><span className="beta-chip">EXPERIMENTAL</span></div>
              {dashboard.forecast.available ? <>
                <div className="forecast-time-row"><div><div className="forecast-label">Signal estimate</div><strong>{formatTime(dashboard.forecast.estimate_seconds)}</strong></div><span className="estimate-range">{formatTime(dashboard.forecast.low_seconds)}<br/><i>to</i><br/>{formatTime(dashboard.forecast.high_seconds)}</span></div>
                <div className="confidence-row"><span className={`confidence-dot ${dashboard.forecast.confidence === 'Moderate' ? 'moderate' : ''}`}/><b>{dashboard.forecast.confidence} confidence</b><span>{dashboard.forecast.evidence_count} {dashboard.forecast.method === 'race_results' ? 'results' : 'runs'}</span></div>
                {dashboard.forecast.garmin_seconds && <div className="compare-row"><span>Garmin Connect</span><b>{formatTime(dashboard.forecast.garmin_seconds)}</b><span className="compare-gap">{formatGap(dashboard.forecast.garmin_seconds - dashboard.forecast.estimate_seconds)}</span></div>}
                <p className="forecast-explain">{dashboard.forecast.explanation}</p>
                <button className="evidence-toggle" onClick={() => setShowEvidence(!showEvidence)}>{showEvidence ? 'Hide supporting efforts' : 'See supporting efforts'}<ChevronDown size={13} className={showEvidence ? 'rotated' : ''}/></button>
                {showEvidence && <div className="evidence-list">{dashboard.forecast.evidence.map((effort, index) => <div className="evidence-row" key={`${effort.date}-${index}`}><span>{formatDate(effort.date)}</span><b>{effort.label}</b><span>{effort.distance_km.toFixed(2)} km</span><b>{formatTime(effort.time_seconds)}</b><small>{effort.source === 'result' ? 'RACE / TT' : 'TRAINING'}</small></div>)}</div>}
              </> : <div className="forecast-empty"><div className="empty-target"><Target size={21}/></div><b>Not enough run-specific evidence yet</b><span>{dashboard.forecast.explanation}</span></div>}
              <div className="forecast-actions"><button className="secondary-btn" onClick={() => mode === 'demo' ? setDrawer('demo-results') : setDrawer('results')}><Plus size={14}/> Log race / time trial</button><button className="plain-icon" title="Set Garmin 10K prediction" onClick={() => setDrawer('garmin-time')}><Settings2 size={15}/></button></div>
            </div>
          </section>

          <section className="observations-panel">
              <div className="observations-intro"><div className="section-kicker">LAST 7 DAYS VS PRIOR 7</div><h2>What changed</h2><span>Observed patterns, not causal explanations.</span></div>
            <div className="observation-list">{dashboard.observed_patterns?.length ? dashboard.observed_patterns.map((item, index) => <div className="observation" key={`${item.title}-${index}`}><span className="observation-arrow">{item.title.includes('up') ? <ArrowUpRight size={16}/> : item.title.includes('down') ? <ArrowDownRight size={16}/> : <TrendingUp size={15}/>}</span><div><b>{item.title}</b><span>{item.detail}</span></div></div>) : <div className="observations-empty">Two weeks of health and activity data are needed to compare changes.</div>}</div>
            <div className="observation-note"><Info size={14}/> Associations can guide questions; they don’t explain cause.</div>
          </section>

          <section className="panel activity-panel" id="activity-section">
            <div className="panel-heading activity-heading"><div><div className="section-kicker">RECENT TRAINING</div><h2>Activity log <span className="muted-count">{visibleActivities.length}</span></h2></div><div className="activity-tools"><div className="search-box"><Search size={14}/><input placeholder="Find an activity" value={search} onChange={e => setSearch(e.target.value)}/></div><div className="sport-filter"><button onClick={() => setSport(sport === 'All sports' ? 'Run' : 'All sports')}>{sport}<ChevronDown size={14}/></button><div className="filter-menu">{['All sports', ...new Set(activities.map(a => a.sport))].map(s => <button key={s} onClick={() => setSport(s)}>{s}{sport === s && <Check size={13}/>}</button>)}</div></div></div></div>
            <div className="activity-table-wrap"><table className="activity-table"><thead><tr><th>ACTIVITY</th><th>DATE</th><th>DURATION</th><th>DISTANCE</th><th>AVG HR</th><th>LOAD / NOTE</th></tr></thead><tbody>
              {visibleActivities.slice(0, 8).map(a => <ActivityRow key={a.activity_id} activity={a} mode={mode} onNoteSaved={load} setToast={setToast}/>) }
            </tbody></table>{visibleActivities.length === 0 && <div className="no-activities">No activities match this view.</div>}</div>
            <div className="table-bottom"><span>Recent {Math.min(8, visibleActivities.length)} of {visibleActivities.length} activities</span><button onClick={() => setDays(days === 30 ? 90 : 30)}>View {days === 30 ? '90 days' : '30 days'} <ArrowRight size={13}/></button></div>
          </section>

          <footer className="page-footer"><div><span className="footer-mark">s.</span><span>Garmin Signal</span><i/>A personal analytics experiment</div><div><LockKeyhole size={13}/> Your Garmin data stays on this device <span className="footer-version">v0.1.0</span></div></footer>
        </>}
      </div>
    </main>
    {drawer && <Drawer type={drawer} onClose={() => setDrawer('')} settings={settings} garminTime={garminTime} setGarminTime={setGarminTime} onSaveGarmin={saveGarminTime} onAddResult={addResult} mode={mode} />}
    {toast && <div className="toast"><span><Check size={14}/></span>{toast}<button onClick={() => setToast('')}><X size={14}/></button></div>}
  </div>
}

function MetricCard({ label, value, unit, delta, icon, tone, footer }) {
  return <div className={`metric-card tone-${tone}`}><div className="metric-top"><span>{label}</span><div className="metric-icon">{icon}</div></div><div className="metric-value">{value}<span>{unit}</span></div><div className="metric-bottom"><span className="metric-delta">{delta}</span><span className="metric-foot">{footer}</span></div></div>
}

function topSports(sports) { return [...sports].sort((a, b) => b.hours - a.hours).slice(0, 3).map(s => [s.sport, COLORS[s.sport] || '#9fa3a0']) }
function mixInsight(sports) {
  const alt = sports.filter(s => s.sport !== 'Run').reduce((n, s) => n + s.hours, 0)
  return alt > 0 ? `${alt.toFixed(1)} hours from sports beyond running` : 'A run-focused training block'
}
function VolumeChart({ data, activities }) {
  const weeks = data.slice(-12)
  const groups = weeks.map(w => {
    const vals = {}
    activities.filter(a => a.start_date >= w.week && a.start_date < nextWeek(w.week)).forEach(a => { vals[a.sport] = (vals[a.sport] || 0) + (a.duration_seconds || 0) / 3600 })
    return { ...w, vals }
  })
  const max = Math.max(5, ...groups.map(x => x.duration_hours))
  return <div className="volume-chart"><div className="y-labels"><span>{max.toFixed(0)}h</span><span>{(max * .66).toFixed(0)}h</span><span>{(max * .33).toFixed(0)}h</span><span>0h</span></div><div className="bar-area"><div className="grid-lines"><i/><i/><i/><i/></div><div className="bars">{groups.map((w, i) => <div className="bar-column" key={w.week}><div className="bar-stack" style={{ height: `${Math.max(3, (w.duration_hours / max) * 100)}%` }}>{Object.entries(w.vals).sort((a,b) => b[1]-a[1]).map(([name, hours]) => <i key={name} style={{ height: `${hours / w.duration_hours * 100}%`, background: COLORS[name] || '#9fa3a0' }} title={`${name}: ${hours.toFixed(1)}h`}/>)}</div><span className={i === groups.length - 1 ? 'bar-tick current' : 'bar-tick'}/></div>)}</div></div></div>
}
function SportMix({ sports }) {
  const total = sports.reduce((n, s) => n + s.hours, 0)
  const scaleTotal = total || 1
  let cursor = 0
  const gradient = sports.map(s => { const start = cursor; cursor += s.hours / scaleTotal * 100; return `${COLORS[s.sport] || '#9fa3a0'} ${start}% ${cursor}%` }).join(', ')
  return <><div className="donut-wrap"><div className="donut" style={{ background: `conic-gradient(${gradient || '#dfe2dc 0 100%'})` }}><div className="donut-hole"><strong>{total.toFixed(1)}</strong><span>HOURS</span></div></div><div className="donut-summary"><span>Logged</span><b>{sports.reduce((n, s) => n + s.sessions, 0)}<small> sessions</small></b><span className="donut-note">across {sports.length} sports</span></div></div><div className="sport-legend">{sports.slice(0, 5).map(s => { const Icon = ICONS[s.sport] || Activity; return <div className="legend-row" key={s.sport}><div className="legend-name"><i style={{ background: COLORS[s.sport] || '#9fa3a0' }}/><Icon size={14}/>{s.sport}</div><div className="legend-values"><b>{s.hours.toFixed(1)} h</b><span>{Math.round(s.hours / scaleTotal * 100)}%</span><small>HR load {s.hr_load.toFixed(0)}</small></div></div>})}</div></>
}
function RecoveryChart({ data }) {
  const rows = data.slice(-28); const hrv = rows.map(d => d.hrv_ms).filter(Number.isFinite); const sleep = rows.map(d => d.sleep_seconds).filter(Number.isFinite)
  const hrvMin = Math.min(...hrv, 35), hrvMax = Math.max(...hrv, 65)
  const points = rows.map((d, i) => { const x = rows.length < 2 ? 0 : i / (rows.length - 1) * 100; const y = 77 - ((d.hrv_ms - hrvMin) / (hrvMax - hrvMin || 1)) * 58; return `${x},${y}` }).join(' ')
  const bars = rows.map((d, i) => <rect key={d.metric_date} x={i / rows.length * 100} y={76 - (d.sleep_seconds || 0) / 3600 / 10 * 55} width={100 / rows.length * .48} height={(d.sleep_seconds || 0) / 3600 / 10 * 55} rx="1.5" fill="#b6c9ec" opacity=".85"/>)
  return <div className="recovery-chart"><div className="recovery-y"><span>60</span><span>50</span><span>40</span></div><svg viewBox="0 0 100 82" preserveAspectRatio="none" aria-label="28 day HRV and sleep trend"><line x1="0" y1="18" x2="100" y2="18" className="svg-grid"/><line x1="0" y1="47" x2="100" y2="47" className="svg-grid"/><line x1="0" y1="76" x2="100" y2="76" className="svg-grid"/>{bars}<polyline points={points} fill="none" stroke="#3e796b" strokeWidth="1.4" vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round"/></svg><div className="recovery-date-start">{rows[0]?.metric_date.slice(5)}</div><div className="recovery-date-end">{rows.at(-1)?.metric_date.slice(5)}</div><div className="recovery-averages"><span><i className="avg-hrv"/>{hrv.length ? `${(hrv.reduce((a,b)=>a+b,0)/hrv.length).toFixed(0)} ms` : '—'} <small>avg HRV</small></span><span><i className="avg-sleep"/>{sleep.length ? `${(sleep.reduce((a,b)=>a+b,0)/sleep.length/3600).toFixed(1)}h` : '—'} <small>avg sleep</small></span></div></div>
}
function ActivityRow({ activity: a, mode, onNoteSaved, setToast }) {
  const [editing, setEditing] = useState(false); const [rpe, setRpe] = useState(''); const [note, setNote] = useState('')
  const Icon = ICONS[a.sport] || Activity
  async function save() {
    try { await api(`/api/activities/${encodeURIComponent(a.activity_id)}/note?mode=${mode}`, { method: 'PUT', body: JSON.stringify({ rpe: Number(rpe), note }) }); setEditing(false); setToast('Session context saved'); onNoteSaved() } catch (e) { setToast(e.message) }
  }
  return <tr><td><div className="activity-name"><span className="activity-icon" style={{ color: COLORS[a.sport] || '#717b75' }}><Icon size={15}/></span><span><b>{a.name}</b><small>{a.sport}</small></span></div></td><td className="mono">{formatDate(a.start_date)}</td><td className="mono">{formatDuration(a.duration_seconds)}</td><td className="mono">{a.distance_meters ? `${(a.distance_meters / 1000).toFixed(2)} km` : '—'}</td><td className="mono">{a.average_hr ? `${Math.round(a.average_hr)} bpm` : '—'}</td><td>{editing ? <div className="inline-note"><select value={rpe} onChange={e => setRpe(e.target.value)}><option value="">RPE</option>{[1,2,3,4,5,6,7,8,9,10].map(n=><option key={n} value={n}>{n}</option>)}</select><input value={note} onChange={e=>setNote(e.target.value)} placeholder="Short note"/><button onClick={save} disabled={!rpe}><Check size={13}/></button><button onClick={()=>setEditing(false)}><X size={13}/></button></div> : a.note ? <button className="saved-note" onClick={()=>{setRpe(String(a.note.rpe));setNote(a.note.note);setEditing(true)}}><span className="rpe-pill">RPE {a.note.rpe}</span>{a.note.note || 'Logged'}</button> : <button className="add-note" onClick={()=>setEditing(true)} disabled={mode === 'demo'} title={mode === 'demo' ? 'Demo data is read-only' : 'Add perceived effort'}><Plus size={13}/>{mode === 'demo' ? '—' : 'Add RPE'}</button>}</td></tr>
}
function Drawer({ type, onClose, settings, garminTime, setGarminTime, onSaveGarmin, onAddResult, mode }) {
  const [dateValue, setDateValue] = useState(new Date().toISOString().slice(0,10)); const [distance, setDistance] = useState('10000'); const [time, setTime] = useState(''); const [label, setLabel] = useState('Race or time trial')
  const [logs, setLogs] = useState([]); const [logLevel, setLogLevel] = useState(''); const [logsLoading, setLogsLoading] = useState(false); const [logsError, setLogsError] = useState('')
  const titles = { about: 'About your training signal', settings: 'Workspace settings', connect: 'Connect your Garmin', 'garmin-time': 'Garmin 10K estimate', results: 'Log a race or time trial', logs: 'Application logs', 'demo-results': 'Demo data is read-only' }
  async function refreshLogs(level = logLevel) { setLogsLoading(true); setLogsError(''); try { const data = await api(`/api/logs?limit=200${level ? `&level=${level}` : ''}`); setLogs(data.entries || []) } catch (e) { setLogsError(e.message) } finally { setLogsLoading(false) } }
  useEffect(() => { if (type === 'logs') refreshLogs() }, [type])
  function submit(e) { e.preventDefault(); onAddResult({ event_date: dateValue, distance_meters: Number(distance), time_seconds: timeToSeconds(time), label }) }
  return <div className="drawer-scrim" onMouseDown={e => e.target === e.currentTarget && onClose()}><aside className="drawer"><div className="drawer-head"><span className="section-kicker">GARMIN SIGNAL</span><button onClick={onClose}><X size={18}/></button></div><h2>{titles[type]}</h2>
    {type === 'about' && <div className="drawer-copy"><p>Signal combines run-specific performance with your wider sport week. It shows associations and data quality, not causal claims or medical advice.</p><div className="drawer-info"><Info size={16}/><span>Heart-rate duration load is a transparent proxy. In court and field sports it can miss accelerations, jumps, and muscular demands. Use optional session RPE notes as context.</span></div><h3>Projection method</h3><p>When available, Signal uses logged race or time-trial efforts and Riegel distance scaling. Otherwise it can show a low-confidence training-based projection after enough runs. The range is a practical uncertainty band, not a statistical guarantee.</p><div className="drawer-citation">Garmin’s documented Personal API does not list a race-prediction endpoint. Enter the Garmin Connect value manually to compare.</div></div>}
    {type === 'settings' && <div className="drawer-copy"><div className="setting-line"><div><b>Workspace mode</b><span>{mode === 'demo' ? 'Synthetic data, read-only' : 'Personal Garmin data'}</span></div><span className={`pill ${mode}`}>{mode}</span></div><div className="setting-line"><div><b>Garmin API key</b><span>{settings.live_configured ? 'Configured in backend environment' : 'Not configured'}</span></div><span className={`status-dot ${settings.live_configured ? 'good' : ''}`}/></div><div className="drawer-info"><LockKeyhole size={16}/><span>Keys and access tokens stay on the backend. Never put them in the frontend or commit `.env`.</span></div><div className="drawer-citation">Data is cached in the local SQLite database in backend/data. Demo mode reads a separate synthetic fixture.</div></div>}
    {type === 'logs' && <div className="logs-view"><p>Recent backend requests and sync outcomes. Request bodies, activity data, and credentials are not written to logs.</p><div className="logs-toolbar"><select aria-label="Filter logs by level" value={logLevel} onChange={e=>{setLogLevel(e.target.value);refreshLogs(e.target.value)}}><option value="">All levels</option>{['INFO','WARNING','ERROR'].map(level=><option key={level}>{level}</option>)}</select><button onClick={()=>refreshLogs()} disabled={logsLoading}><RefreshCw size={13} className={logsLoading ? 'spin' : ''}/>Refresh</button></div>{logsError && <div className="log-error">{logsError}</div>}<div className="log-list">{logsLoading && !logs.length ? <div className="logs-empty">Loading diagnostics…</div> : logs.length ? [...logs].reverse().map((row,i)=><article className={`log-entry log-${String(row.level||'info').toLowerCase()}`} key={`${row.timestamp}-${i}`}><div className="log-entry-top"><span className="log-level">{row.level}</span><time>{formatLogTime(row.timestamp)}</time></div><b>{row.message}</b><div className="log-entry-meta">{row.method && <span>{row.method}</span>}{row.route && <code>{row.route}</code>}{row.status_code && <span className="log-status">{row.status_code}</span>}{Number.isFinite(row.duration_ms) && <span>{row.duration_ms} ms</span>}</div>{row.request_id && <small>Request ID · {row.request_id}</small>}</article>) : <div className="logs-empty">No diagnostics yet. Use the app or try a Garmin sync to generate entries.</div>}</div></div>}
    {type === 'connect' && <div className="drawer-copy"><p>1. Create a Personal API key in Garmin Connect Web.</p><p>2. Copy <code>backend/.env.example</code> to <code>backend/.env</code> and set <code>GARMIN_PERSONAL_API_KEY</code>.</p><p>3. Restart the API, switch to My data, then choose Sync Garmin.</p><div className="drawer-info"><ShieldCheck size={16}/><span>Garmin displays the key once. Signal sends it only from the local backend to Garmin's token endpoint.</span></div></div>}
    {type === 'garmin-time' && <form className="drawer-form" onSubmit={e=>{e.preventDefault();onSaveGarmin()}}><p>Type the 10K time shown in Garmin Connect. The Personal API does not currently expose this prediction.</p><label>Garmin predicted minutes<input type="number" min="1" step="0.1" value={garminTime} onChange={e=>setGarminTime(e.target.value)} placeholder="e.g. 53"/></label><button className="primary-btn" type="submit">Save comparison <ArrowRight size={15}/></button></form>}
    {type === 'results' && <form className="drawer-form" onSubmit={submit}><p>Use a race or an intentional time trial. This helps anchor your 10K estimate in an actual performance.</p><label>Date<input type="date" value={dateValue} onChange={e=>setDateValue(e.target.value)} required/></label><label>Distance (meters)<input type="number" min="3000" step="1" value={distance} onChange={e=>setDistance(e.target.value)} required/></label><label>Finish time (HH:MM:SS or MM:SS)<input value={time} onChange={e=>setTime(e.target.value)} placeholder="e.g. 25:10" required/></label><label>Label<input value={label} maxLength="80" onChange={e=>setLabel(e.target.value)}/></label><button className="primary-btn" type="submit" disabled={!timeToSeconds(time)}>Add result <ArrowRight size={15}/></button></form>}
    {type === 'demo-results' && <div className="drawer-copy"><div className="demo-readonly"><LockKeyhole size={18}/><b>Synthetic demo is read-only</b><span>Switch to My data to log your own race or time trial. Demo records stay fixed so every visitor sees the same example.</span></div></div>}
    <div className="drawer-footer"><span className="footer-mark">s.</span><span>Personal analytics · Private by design</span></div>
  </aside></div>
}
function nextWeek(d) { const x = new Date(`${d}T00:00:00`); x.setDate(x.getDate()+7); return x.toISOString().slice(0,10) }
function formatLogTime(value) { const parsed = new Date(value); return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString() }
function formatTime(seconds) { if (!Number.isFinite(seconds)) return '—'; const s=Math.round(seconds); return `${Math.floor(s/60)}:${String(s%60).padStart(2,'0')}` }
function formatDuration(seconds) { if (!seconds) return '—'; const s=Math.round(seconds); const h=Math.floor(s/3600),m=Math.floor(s%3600/60); return h ? `${h}h ${String(m).padStart(2,'0')}m` : `${m} min` }
function formatDate(value) { return new Intl.DateTimeFormat('en',{month:'short',day:'numeric'}).format(new Date(`${value}T12:00:00`)) }
function shortDate(value) { return new Intl.DateTimeFormat('en',{month:'short',day:'numeric'}).format(new Date(`${value}T12:00:00`)) }
function timeToSeconds(value) { const parts=String(value||'').split(':').map(Number); if (parts.some(Number.isNaN)) return 0; if(parts.length===3) return parts[0]*3600+parts[1]*60+parts[2]; if(parts.length===2) return parts[0]*60+parts[1]; return 0 }
function trendValue(rows) { const values=rows.slice(-7).map(x=>x.hrv_ms).filter(Number.isFinite); return values.length ? `${(values.reduce((a,b)=>a+b,0)/values.length).toFixed(0)}` : '—' }
function trendLabel(rows) { const values=rows.slice(-7).map(x=>x.hrv_ms).filter(Number.isFinite); return values.length ? '7-day avg HRV · ms' : 'No recovery data yet' }

export default App




function formatGap(seconds) { const gap = Math.round(Math.abs(seconds)); return gap < 60 ? `${gap} sec apart` : `${Math.round(gap / 60)} min apart` }


