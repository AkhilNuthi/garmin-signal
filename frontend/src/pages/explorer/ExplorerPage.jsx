import { Suspense, lazy, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Compass, Crosshair, Map as MapIcon, Pause, Play, ShieldCheck, Trash2, Trophy, X } from 'lucide-react'
import {
  useAddPrivacyZone, useDeletePrivacyZone, useExplorer, useExplorerRecords, useExplorerTiles, useHome, usePrivacyZones, useRouteHeatmap, useTrack,
} from '../../api/hooks.js'
import { useMode } from '../../app/providers/ModeProvider.jsx'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { StackedBars } from '../../components/charts/StackedBars.jsx'
import { sportMeta } from '../../components/sport/sportMeta.js'
import { Button, Card, CardHeader, EmptyState, ErrorState, MethodChip, Pill, Segmented, Skeleton, inputClass } from '../../components/ui/index.jsx'
import { formatDate, formatNumber, formatPace, formatRelativeDay } from '../../lib/format.js'
import { readPref, writePref } from '../../lib/storage.js'
import { addDays } from '../../lib/dates.js'
import { etaLabel, periodRange, replayAt, replaySpan, routePeriods } from './explorerMath.js'
import { useReplay } from './useReplay.js'
import page from '../page.module.css'
import styles from './explorer.module.css'

const ExplorerMap = lazy(() => import('./ExplorerMap.jsx'))
const STREETS_KEY = 'signal.explorer.streets'
const RADII = [[200, '200 m'], [500, '500 m'], [1000, '1 km']]

const MONTHS = Array.from({ length: 12 }, (_, i) => new Intl.DateTimeFormat('en', { month: 'long' }).format(new Date(2000, i, 1)))

export default function ExplorerPage() {
  const summary = useExplorer()
  const [period, setPeriod] = useState({ year: 'all', month: 'all' })
  const hasTiles = summary.data?.totals.tiles > 0
  return (
    <div className={page.page}>
      <header className={page.header}>
        <div>
          <div className={page.eyebrow}>Explorer</div>
          <h2 className={page.title}>Every square you've set foot in.</h2>
          <p className={page.subtitle}>Your GPS routes on a grid of map tiles about 2 km across. Fill squares, grow your cluster, find new ground.</p>
        </div>
        {hasTiles && <PeriodFilter period={period} onChange={setPeriod} />}
      </header>
      {summary.isPending ? <Skeleton height={460} /> : summary.isError ? <ErrorState error={summary.error} onRetry={summary.refetch} /> : (
        hasTiles ? <ExplorerBody data={summary.data} range={periodRange(period.year, period.month)} /> : <NoRoutes />
      )}
    </div>
  )
}

/** Year and month selects that narrow the map, tiles, numbers and records to one period. */
function PeriodFilter({ period, onChange }) {
  const heat = useRouteHeatmap(null)
  const periods = useMemo(() => routePeriods(heat.data?.lines ?? []), [heat.data])
  const months = periods.find(p => p.year === period.year)?.months ?? []
  if (!periods.length) return null
  return (
    <div className={page.controls} role="group" aria-label="Period">
      <label className={page.row}>
        <span className={page.muted}>Year</span>
        <select className={inputClass} value={period.year} onChange={e => onChange({ year: e.target.value, month: 'all' })}>
          <option value="all">All time</option>
          {periods.map(p => <option key={p.year} value={p.year}>{p.year}</option>)}
        </select>
      </label>
      <label className={page.row}>
        <span className={page.muted}>Month</span>
        <select className={inputClass} value={period.month} disabled={period.year === 'all'}
          onChange={e => onChange({ ...period, month: e.target.value })}>
          <option value="all">All months</option>
          {months.map(m => <option key={m} value={String(m)}>{MONTHS[m - 1]}</option>)}
        </select>
      </label>
    </div>
  )
}

function NoRoutes() {
  const { isDemo } = useMode()
  return (
    <Card>
      <EmptyState icon={Compass} title="No GPS routes yet"
        action={!isDemo && <Link to="/settings#tracks"><Button size="small">GPS route settings</Button></Link>}>
        Routes of your outdoor activities download with each sync, up to 20 at a time. Indoor sports have none.
      </EmptyState>
    </Card>
  )
}

function ExplorerBody({ data, range }) {
  const zoneState = useZoneDraft()
  const [flyTo, setFlyTo] = useState(null)
  const scoped = useExplorerTiles(range).data?.period
  const t = data.totals
  const next = data.next_milestone
  return (
    <>
      {range && scoped ? (
        <div className={page.grid4}>
          <Kpi label="Tiles visited" value={formatNumber(scoped.tiles)} hint={`${formatNumber(scoped.new_tiles)} of them for the first time`} />
          <Kpi label="Max square" value={`${scoped.max_square}×${scoped.max_square}`} hint="from this period's routes alone" />
          <Kpi label="Cluster" value={formatNumber(scoped.cluster)} hint="tiles boxed in on all four sides" />
          <Kpi label="Activities with GPS" value={formatNumber(scoped.gps_activities)} hint={`${formatDate(scoped.since)} – ${formatDate(scoped.until)}`} />
        </div>
      ) : <div className={page.grid4}>
        <Kpi label="Tiles explored" value={formatNumber(t.tiles)} hint={data.tile_km ? `each ≈ ${data.tile_km} km across` : null} />
        <Kpi label="Max square" value={`${t.max_square}×${t.max_square}`}
          hint={data.square_gap ? `${data.square_gap.missing} tile${data.square_gap.missing === 1 ? '' : 's'} to a ${data.square_gap.size}×${data.square_gap.size}` : null} />
        <Kpi label="Cluster" value={formatNumber(t.cluster)} hint="tiles boxed in on all four sides" />
        <Kpi label="New this week" value={`+${t.new_7d}`} hint={`+${t.new_30d} in 30 days`} />
      </div>}
      <MapCard zoneState={zoneState} flyTo={flyTo} range={range} />
      <div className={page.grid2}>
        <RecordsCard range={range} />
        <TargetsCard onPick={setFlyTo} />
      </div>
      <div className={page.wideLeft}>
        <Card>
          <CardHeader kicker="Momentum" title="New tiles per week" actions={<MethodChip method={data.methodology} />} />
          <StackedBars height={200} ariaLabel="New tiles per week, last 12 weeks" format={v => `${Math.round(v)}`}
            data={data.weekly.map(w => ({
              key: w.week_start, label: formatDate(w.week_start), title: `Week of ${formatDate(w.week_start)}`,
              segments: [{ key: 'new', label: 'New tiles', value: w.new_tiles, color: 'var(--accent-strong)' }],
            }))} />
          {next && (
            <p className={page.small}>
              <b>{formatNumber(next.remaining)}</b> tiles to {formatNumber(next.target)}
              {next.eta_days != null ? <> · {etaLabel(next.eta_days)} at your 8-week pace ({next.pace_per_week}/week)</> : ' · explore somewhere new to set a pace'}
            </p>
          )}
        </Card>
        <NewGround recent={data.recent} />
      </div>
      <PrivacyZones state={zoneState} />
    </>
  )
}

function Kpi({ label, value, hint }) {
  return (
    <div className={page.kpi}>
      <span className={page.muted}>{label}</span>
      <span className={styles.kpiValue}>{value}</span>
      {hint && <span className={page.small}>{hint}</span>}
    </div>
  )
}

function NewGround({ recent }) {
  return (
    <Card>
      <CardHeader kicker="Discoveries" title="New ground" />
      {recent.length === 0 ? <p className={page.muted}>No new tiles lately.</p> : (
        <ul className={page.list}>
          {recent.map(r => {
            const { icon: Icon, color } = sportMeta(r.sport)
            return (
              <li key={r.activity_id} className={page.between}>
                <Link to={`?activity=${encodeURIComponent(r.activity_id)}`} className={styles.groundLink}>
                  <Icon size={15} style={{ color }} aria-hidden="true" />
                  <span className={page.truncate}>{r.name ?? r.sport}</span>
                  <span className={page.muted}>{formatRelativeDay(r.start_date)}</span>
                </Link>
                <Pill tone="accent">+{r.new_tiles}</Pill>
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}

function MapCard({ zoneState, flyTo, range }) {
  const { notify } = useToast()
  const [params, setParams] = useSearchParams()
  const activity = params.get('activity')
  const [sport, setSport] = useState('all')
  const [layers, setLayers] = useState({ heat: true, tiles: true, square: true, targets: true })
  const [streets, setStreets] = useState(() => readPref(STREETS_KEY) === 'on')
  const tiles = useExplorerTiles(range)
  const heat = useRouteHeatmap(sport === 'all' ? null : sport, range)
  const allHeat = useRouteHeatmap(null)
  const track = useTrack(activity)
  const home = useHome()
  const sports = useMemo(() => [...new Set((allHeat.data?.lines ?? []).map(l => l.sport))].sort(), [allHeat.data])
  const span = useMemo(() => tiles.data && replaySpan(tiles.data.tiles, tiles.data.hidden_dates), [tiles.data])
  const replay = useReplay(span?.days ?? 0)
  const cutoff = replay.active && span ? addDays(span.start, replay.day) : null
  const frame = useMemo(() => cutoff && replayAt(tiles.data.tiles, tiles.data.hidden_dates ?? [], heat.data?.lines ?? [], cutoff),
    [cutoff, tiles.data, heat.data])
  const mapTiles = frame ? { ...tiles.data, tiles: frame.tiles, max_square: frame.square, gap: null, targets: null } : tiles.data

  const toggleStreets = () => {
    const next = !streets
    setStreets(next)
    writePref(STREETS_KEY, next ? 'on' : null)
    if (next) notify('Streets on: map images now come from OpenFreeMap, which can see the area you are viewing.')
  }
  const toggle = key => setLayers(l => ({ ...l, [key]: !l[key] }))

  return (
    <Card id="explorer-map">
      <CardHeader kicker="The map" title={track.data ? `${track.data.sport} · ${formatDate(track.data.date)}` : 'Your tiles and routes'}
        actions={track.data && (
          <Button size="small" variant="ghost" icon={X} onClick={() => setParams({})}>
            {track.data.new_tiles ? `+${track.data.new_tiles} new tiles` : 'Clear'}
          </Button>
        )} />
      <div className={styles.toolbar}>
        <div className={styles.toggles} role="group" aria-label="Map layers">
          {[['heat', 'Heatmap'], ['tiles', 'Tiles'], ['square', 'Square'], ['targets', 'Targets']].map(([key, label]) => (
            <label key={key} className={page.row}><input type="checkbox" checked={layers[key]} onChange={() => toggle(key)} /> {label}</label>
          ))}
          <label className={page.row}><input type="checkbox" checked={streets} onChange={toggleStreets} /> Streets</label>
        </div>
        {sports.length > 1 && <Segmented label="Sport" value={sport} onChange={setSport} options={[['all', 'All'], ...sports.map(s => [s, s])]} />}
      </div>
      {tiles.isError ? <ErrorState error={tiles.error} onRetry={tiles.refetch} /> : (
        <Suspense fallback={<Skeleton height={460} />}>
          <ExplorerMap tiles={mapTiles} lines={frame?.lines ?? heat.data?.lines ?? []} track={track.data} zones={zoneState.zones}
            draftZone={zoneState.draft} homeOutline={home.data?.home?.levels?.city?.outline} layers={layers} streets={streets}
            placing={zoneState.placing} onPick={zoneState.pick} flyTo={flyTo} />
        </Suspense>
      )}
      {zoneState.placing && <ZoneDraftBar state={zoneState} />}
      {span && span.days > 0 && <ReplayBar replay={replay} span={span} date={cutoff ?? span.end} count={frame?.count ?? tiles.data.tiles.length + (tiles.data.hidden ?? 0)} />}
      <p className={page.small}>
        <MapIcon size={12} aria-hidden="true" /> Routes and tiles stay on this computer.
        {tiles.data?.hidden > 0 && ` ${formatNumber(tiles.data.hidden)} tile${tiles.data.hidden === 1 ? ' is' : 's are'} hidden by privacy zones.`}
        {streets ? ' Street map © OpenFreeMap, OpenMapTiles, OpenStreetMap contributors.' : ' Turn on Streets for a street map (loaded from OpenFreeMap).'}
      </p>
    </Card>
  )
}

const recordValue = r => (r.unit === 'sec/km' ? formatPace(r.value) : `${formatNumber(r.value, r.unit === 'km' ? 2 : 0)} ${r.unit}`)

/** Personal records that have a route; picking one draws it on the map. */
function RecordsCard({ range }) {
  const records = useExplorerRecords(range)
  const [params, setParams] = useSearchParams()
  const open = id => {
    setParams({ activity: id })
    document.getElementById('explorer-map')?.scrollIntoView?.({ block: 'nearest' })
  }
  return (
    <Card>
      <CardHeader kicker="Records" title={range ? 'Best routes in this period' : 'Personal records'} actions={<Trophy size={16} aria-hidden="true" />} />
      {records.isError ? <ErrorState error={records.error} onRetry={records.refetch} /> : !records.data ? <Skeleton height={160} /> :
        records.data.length === 0 ? <p className={page.muted}>No records with a GPS route in this period.</p> : (
          <ul className={page.list}>
            {records.data.map(r => {
              const { icon: Icon, color } = sportMeta(r.sport)
              const current = params.get('activity') === r.activity_id
              return (
                <li key={r.id}>
                  <button type="button" className={`${styles.recordButton} ${page.between}`} aria-pressed={current} onClick={() => open(r.activity_id)}>
                    <span className={page.row}>
                      <Icon size={15} style={{ color }} aria-hidden="true" />
                      <span>{r.title}</span>
                      <span className={page.muted}>{formatDate(r.date, { day: 'numeric', month: 'short', year: 'numeric' })}</span>
                    </span>
                    <b>{recordValue(r)}</b>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      <p className={page.small}>Pick a record to draw its route on the map.</p>
    </Card>
  )
}

const ORIGINS = { home: 'from your home city', cluster: 'from the middle of your cluster', tiles: 'from the middle of your tiles' }

/** Unvisited tiles worth a trip: the cheapest way to grow the max square, and the nearest new tiles. */
function TargetsCard({ onPick }) {
  const tiles = useExplorerTiles()
  const targets = tiles.data?.targets
  if (!targets) return null
  const size = tiles.data.gap?.size
  const pick = t => {
    onPick({ x: t.x, y: t.y })
    document.getElementById('explorer-map')?.scrollIntoView?.({ block: 'nearest' })
  }
  const list = items => (
    <ul className={page.list}>
      {items.map(t => (
        <li key={`${t.x},${t.y}`}>
          <button type="button" className={styles.targetButton} onClick={() => pick(t)} aria-label={`Show tile ${t.km} km ${t.direction} on the map`}>
            <Crosshair size={14} aria-hidden="true" /> <b>{t.km} km</b> <span className={page.muted}>{t.direction}</span>
          </button>
        </li>
      ))}
    </ul>
  )
  return (
    <Card>
      <CardHeader kicker="Targets" title="Where to explore next" />
      <div className={page.stack}>
        <div className={page.stack}>
          <b>{targets.square.length ? `${targets.square.length} tile${targets.square.length === 1 ? '' : 's'} to a ${size}×${size} square` : 'Square targets hidden'}</b>
          {targets.square.length ? list(targets.square) : <p className={page.small}>The tiles that would grow your square are inside a privacy zone.</p>}
        </div>
        <div className={page.stack}>
          <b>Nearest new tiles</b>
          {list(targets.nearest)}
        </div>
      </div>
      <p className={page.small}>Straight-line distance {ORIGINS[targets.origin]} to each tile's centre. Pick one to see it on the map (orange).</p>
    </Card>
  )
}

/** Play/pause and a date scrubber that redraw the map as it stood on each day, tile by tile. */
function ReplayBar({ replay, span, date, count }) {
  const label = formatDate(date, { day: 'numeric', month: 'short', year: 'numeric' })
  return (
    <div className={styles.replay} role="group" aria-label="Unlock replay">
      <Button size="small" variant={replay.playing ? undefined : 'primary'} icon={replay.playing ? Pause : Play}
        onClick={replay.playing ? replay.pause : replay.play}>
        {replay.playing ? 'Pause' : 'Replay unlocks'}
      </Button>
      <input type="range" className={styles.scrubber} min={0} max={span.days} step={1} value={replay.day ?? span.days}
        onChange={e => replay.seek(Number(e.target.value))} aria-label="Replay date" aria-valuetext={label} />
      <span className={styles.replayDate}>{label}</span>
      <span className={styles.replayCount}><b>{formatNumber(count)}</b> tile{count === 1 ? '' : 's'}</span>
      {replay.active && !replay.playing && (
        <Button size="small" variant="ghost" icon={X} iconOnly aria-label="Exit replay" onClick={replay.reset} />
      )}
    </div>
  )
}

// --- privacy zones ------------------------------------------------------------------------------

/** Zone list plus the "click the map to place a zone" draft, shared by the map card and the zones card. */
function useZoneDraft() {
  const zones = usePrivacyZones()
  const [placing, setPlacing] = useState(false)
  const [draft, setDraft] = useState(null)
  return {
    zones: zones.data ?? [],
    placing,
    draft,
    start: () => { setPlacing(true); setDraft(null) },
    cancel: () => { setPlacing(false); setDraft(null) },
    pick: ({ lat, lon }) => setDraft(d => ({ lat, lon, radius_m: d?.radius_m ?? 500 })),
    radius: r => setDraft(d => (d ? { ...d, radius_m: r } : d)),
  }
}

function ZoneDraftBar({ state }) {
  const add = useAddPrivacyZone()
  const { notify } = useToast()
  const save = () => add.mutate({ lat: state.draft.lat, lon: state.draft.lon, radius_m: state.draft.radius_m }, {
    onSuccess: () => { notify('Privacy zone saved. Routes and tiles inside it are hidden.'); state.cancel() },
    onError: e => notify(e.message, 'error'),
  })
  return (
    <div className={styles.draftBar} role="status">
      {state.draft ? (
        <>
          <Segmented label="Zone radius" value={state.draft.radius_m} onChange={state.radius} options={RADII} />
          <Button size="small" variant="primary" onClick={save} disabled={add.isPending}>Save zone</Button>
        </>
      ) : <span>Click the map where the zone should be centred.</span>}
      <Button size="small" variant="ghost" onClick={state.cancel}>Cancel</Button>
    </div>
  )
}

function PrivacyZones({ state }) {
  const { isDemo } = useMode()
  const remove = useDeletePrivacyZone()
  const { notify } = useToast()
  if (isDemo) return null
  return (
    <Card id="privacy-zones">
      <CardHeader kicker="Privacy" title="Privacy zones" actions={<ShieldCheck size={16} />} />
      <div className={page.stack}>
        <p className={page.small}>
          A zone is a circle you place around home or work: route lines inside it are cut from the heatmap, tracks and previews, and the
          tiles it touches are hidden (they still count), so a shared screenshot doesn't show where you start and finish. AI tools never receive coordinates.
        </p>
        {state.zones.length > 0 && (
          <ul className={page.list}>
            {state.zones.map(z => (
              <li key={z.zone_id} className={page.between}>
                <span>{z.label || 'Zone'} · {z.radius_m >= 1000 ? `${z.radius_m / 1000} km` : `${z.radius_m} m`}</span>
                <Button size="small" variant="ghost" icon={Trash2} iconOnly aria-label="Delete zone" disabled={remove.isPending}
                  onClick={() => remove.mutate(z.zone_id, { onError: e => notify(e.message, 'error') })} />
              </li>
            ))}
          </ul>
        )}
        {!state.placing && <div><Button size="small" onClick={state.start}>Add a zone on the map</Button></div>}
      </div>
    </Card>
  )
}
