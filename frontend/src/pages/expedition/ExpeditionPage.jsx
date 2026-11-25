import { Link } from 'react-router-dom'
import {
  Award, Building2, CalendarCheck, Compass, Flag, Flame, Footprints, Globe, Grid3x3, House, Lock, Map, Medal, MoonStar, Mountain, NotebookPen,
  Repeat, Rocket, Shapes, Sparkles, Square, Sunrise, Trophy,
} from 'lucide-react'
import { useAchievements, useHome, useJourney, usePredictions } from '../../api/hooks.js'
import { addDays, latestByTarget } from '../../lib/predictions.js'
import { useMode } from '../../app/providers/ModeProvider.jsx'
import { LineChart } from '../../components/charts/LineChart.jsx'
import { Button, Card, CardHeader, EmptyState, ErrorState, MethodChip, ProgressBar, Ring, Skeleton } from '../../components/ui/index.jsx'
import { formatCompact, formatDate, formatKm, formatNumber } from '../../lib/format.js'
import page from '../page.module.css'
import { EverestClimb } from './EverestClimb.jsx'
import { Globe3D } from './Globe3D.jsx'
import { stationFill } from './globeMath.js'
import styles from './expedition.module.css'

export const BADGE_ICONS = {
  footprints: Footprints, building: Building2, map: Map, flag: Flag, globe: Globe, medal: Medal, 'calendar-check': CalendarCheck,
  trophy: Trophy, shapes: Shapes, repeat: Repeat, sunrise: Sunrise, 'moon-star': MoonStar, flame: Flame, mountain: Mountain,
  'notebook-pen': NotebookPen, compass: Compass, square: Square, 'grid-3x3': Grid3x3, sparkles: Sparkles, house: House,
}

export default function ExpeditionPage() {
  const journey = useJourney()
  const achievements = useAchievements()
  return (
    <div className={page.page} data-zone="expedition">
      {journey.isPending ? <Skeleton height={420} /> : journey.isError ? <ErrorState error={journey.error} onRetry={journey.refetch} /> : (
        <>
          <Hero journey={journey.data} />
          {journey.data.totals.steps > 0 && <JourneyDetails journey={journey.data} />}
        </>
      )}
      <Card id="badges">
        <CardHeader kicker="Trophy cabinet" title="Badges" actions={achievements.data && <span className={page.muted}>{achievements.data.earned_count} of {achievements.data.badges.length} earned</span>} />
        {achievements.isPending ? <Skeleton height={200} /> : achievements.isError ? <ErrorState error={achievements.error} /> : <BadgeShelf badges={achievements.data.badges} />}
      </Card>
    </div>
  )
}

const GEO_ICONS = { home: House, city: Building2, state: Map, country: Flag, earth: Globe }


function milestoneStatus(m) {
  if (m.reached_on) return formatDate(m.reached_on, { month: 'short', year: 'numeric' })
  return m.eta ? `≈ ${formatDate(m.eta, { month: 'short', year: 'numeric' })}` : 'locked'
}

function Hero({ journey }) {
  const { totals, earth, milestones } = journey
  const { isDemo } = useMode()
  const home = useHome()
  const levels = home.data?.home?.levels
  const outlines = levels ? { city: levels.city?.outline, state: levels.state?.outline, country: levels.country?.outline } : null
  const pct = earth.progress * 100
  return (
    <section className={styles.hero} aria-labelledby="expedition-title">
      <div className={styles.stars} aria-hidden="true" />
      <div className={styles.heroGrid}>
        <div className={styles.heroText}>
          <span className={styles.heroKicker}><Rocket size={13} /> The Expedition</span>
          <h2 id="expedition-title" className={styles.heroTitle}>
            {totals.steps > 0 ? <>{formatNumber(totals.steps)} steps</> : 'Your walk around the Earth'}
          </h2>
          <p className={styles.heroSub}>
            {totals.steps > 0
              ? <>That's <b>{formatKm(totals.distance_m, 0)}</b> on foot since {formatDate(journey.start_date, { day: 'numeric', month: 'long', year: 'numeric' })}.</>
              : 'Count every step since you strapped on your watch.'}
          </p>
          {!journey.configured && (
            <div className={styles.cta}>
              <span>Set the date you got your watch to backfill your full step history.</span>
              <Link to="/settings#expedition"><Button variant="primary" size="small">Set start date</Button></Link>
            </div>
          )}
          {journey.configured && !journey.home && !isDemo && (
            <div className={styles.cta}>
              <span>Add your home city to walk around your city, state and country, and see how far you would have got from home.</span>
              <Link to="/settings#home"><Button variant="primary" size="small">Set home city</Button></Link>
            </div>
          )}
          <span className={styles.globeHint}>Drag the globe to look around · double-click to return</span>
        </div>
        <Globe3D home={journey.home} lapProgress={earth.lap_progress} laps={earth.laps} outlines={outlines} />
      </div>

      {journey.geo_milestones?.length > 0 ? <GeoTrack journey={journey} /> : (
      <>

      <div className={styles.track} role="img" aria-label={`${pct.toFixed(2)}% of the way around the world (50 million steps)`}>
        <div className={styles.trackBar}><span style={{ width: `${Math.min(100, pct)}%` }} /></div>
        {milestones.map((m, i) => {
          const Icon = BADGE_ICONS[m.icon] ?? Flag
          const position = (m.steps / earth.target_steps) * 100
          // The first milestones sit close together near the start, so anchor/stagger their labels.
          const placement = i === 0 ? styles.markerStart : i === milestones.length - 1 ? styles.markerEnd : i === 1 ? styles.markerStagger : ''
          return (
            <div key={m.id} className={`${styles.marker} ${placement} ${m.reached_on ? styles.markerLit : ''}`} style={{ left: `${position}%` }}>
              <span className={styles.markerIcon}><Icon size={14} /></span>
              <span className={styles.markerLabel}>
                <b>{m.name}</b>
                <small>{formatCompact(m.steps)} · {m.reached_on ? formatDate(m.reached_on, { month: 'short', year: 'numeric' }) : m.eta ? `≈ ${formatDate(m.eta, { month: 'short', year: 'numeric' })}` : 'locked'}</small>
              </span>
            </div>
          )
        })}
      </div>
      <div className={styles.trackFoot}>
        <span>{pct.toFixed(2)}% around the world</span>
        <span>{formatCompact(earth.target_steps)} steps ≈ {formatKm(earth.circumference_m, 0)}</span>
      </div>
      </>
      )}
    </section>
  )
}

function GeoTrack({ journey }) {
  const { geo_milestones: items, totals, earth, home } = journey
  const stations = [{ id: 'home', name: home.name, start: true, reached_on: journey.start_date }, ...items]
  const gap = 100 / (stations.length - 1)
  return (
    <>
      <div className={`${styles.track} ${styles.stations}`} role="img"
        aria-label={`${formatKm(totals.distance_m, 0)} walked from ${home.name}: ${items.map(m => `${m.name} ${m.reached_on ? 'reached' : 'not yet'}`).join(', ')}`}>
        <div className={styles.trackBar}><span style={{ width: `${stationFill(totals.distance_m, items.map(m => m.distance_m))}%` }} /></div>
        {stations.map((m, i) => {
          const Icon = GEO_ICONS[m.id] ?? Flag
          const placement = i === 0 ? styles.markerStart : i === stations.length - 1 ? styles.markerEnd : ''
          return (
            <div key={m.id} className={`${styles.marker} ${placement} ${m.reached_on ? styles.markerLit : ''}`} style={{ left: `${i * gap}%` }}>
              <span className={styles.markerIcon}><Icon size={14} /></span>
              <span className={styles.markerLabel}>
                <b>{m.start ? 'Home' : m.name}</b>
                <small>{m.start ? m.name : `${formatKm(m.distance_m, 0)} · ${milestoneStatus(m)}`}</small>
              </span>
            </div>
          )
        })}
      </div>
      <div className={styles.trackFoot}>
        <span>{(earth.lap_progress * 100).toFixed(2)}% around the world{earth.laps > 0 ? ` · lap ${earth.laps + 1}` : ''}</span>
        <span>Stations evenly spaced, not to scale</span>
      </div>
    </>
  )
}

function GeoNextCard({ journey }) {
  const next = journey.next_geo_milestone
  const predictions = usePredictions()
  const eta = next && latestByTarget(predictions.data?.items, 'steps_eta')[`eta_days_${next.id}`]
  const items = journey.geo_milestones
  const index = items.findIndex(m => m.id === next?.id)
  const from = index > 0 ? items[index - 1].distance_m : 0
  return (
    <Card className={styles.nextCard}>
      <CardHeader kicker="Next milestone" title={next ? next.name : 'Every boundary walked!'} />
      {next ? (
        <div className={styles.nextBody}>
          <Ring value={(journey.totals.distance_m - from) / (next.distance_m - from)} size={108} stroke={10} color="var(--series-7)"
            label={`${formatKm(next.remaining_m, 0)} to ${next.name}`}>
            <b className={styles.ringBig}>{formatKm(next.remaining_m, 0)}</b>
            <span className={page.muted}>to go</span>
          </Ring>
          <div className={page.stack}>
            <span className={page.small}>{formatKm(next.distance_m, 0)} {next.detail}. At your 30-day pace of <b>{formatKm(journey.pace.meters_per_day_30d, 1)}</b> a day</span>
            <span className={styles.eta}>{next.eta ? `≈ ${formatDate(next.eta, { day: 'numeric', month: 'long', year: 'numeric' })}` : 'Keep walking to get an ETA'}</span>
            {eta && (
              <span className={page.small} title="Monte-Carlo simulation from your own past weeks (Signal ML)">
                80% likely between <b>{formatDate(addDays(eta.target_date, eta.lo), { month: 'short', year: 'numeric' })}</b> and <b>{formatDate(addDays(eta.target_date, eta.hi), { month: 'short', year: 'numeric' })}</b>
              </span>
            )}
          </div>
        </div>
      ) : <EmptyState icon={Globe} title="You have circled the planet">Legendary. Keep going: the Moon is next.</EmptyState>}
    </Card>
  )
}

function JourneyDetails({ journey }) {
  const next = journey.next_milestone
  const landmark = journey.next_landmark
  const passed = journey.landmarks.at(-1)
  return (
    <>
      <div className={page.grid3}>
        {journey.geo_milestones?.length > 0 ? <GeoNextCard journey={journey} /> : (
        <Card className={styles.nextCard}>
          <CardHeader kicker="Next milestone" title={next ? next.name : 'All milestones reached!'} />
          {next ? (
            <div className={styles.nextBody}>
              <Ring value={1 - next.remaining_steps / (next.steps - prevSteps(journey.milestones, next))} size={108} stroke={10} color="var(--series-7)"
                label={`${formatCompact(next.remaining_steps)} steps to ${next.name}`}>
                <b className={styles.ringBig}>{formatCompact(next.remaining_steps)}</b>
                <span className={page.muted}>to go</span>
              </Ring>
              <div className={page.stack}>
                <span className={page.small}>At your 30-day pace of <b>{formatNumber(journey.pace.steps_per_day_30d)}</b> steps/day</span>
                <span className={styles.eta}>{next.eta ? `≈ ${formatDate(next.eta, { day: 'numeric', month: 'long', year: 'numeric' })}` : 'Keep walking to get an ETA'}</span>
              </div>
            </div>
          ) : <EmptyState icon={Globe} title="You've circled the planet">Legendary. Keep going — the Moon is next.</EmptyState>}
        </Card>
        )}
        <Card>
          <CardHeader kicker="As far as…" title={passed ? passed.name : 'Your first landmark'} />
          <div className={page.stack}>
            {passed && <span className={page.small}>Passed on {formatDate(passed.reached_on, { day: 'numeric', month: 'short', year: 'numeric' })} ✓</span>}
            {landmark && (
              <>
                <span className={page.muted}>Next: <b>{landmark.approx ? '≈ ' : ''}{landmark.name}</b> ({formatKm(landmark.distance_m, 0)})</span>
                <ProgressBar value={journey.totals.distance_m / landmark.distance_m} color="var(--series-1)" height={10} label={`Progress to ${landmark.name}`} />
                <span className={page.small}>{formatKm(landmark.remaining_m, 0)} to go{landmark.eta && ` · ≈ ${formatDate(landmark.eta, { month: 'short', year: 'numeric' })}`}</span>
              </>
            )}
            <span className={page.muted}>
              Stride {Math.round(journey.totals.stride_m * 100)} cm ({journey.totals.stride_source}) · {journey.coverage.days_measured} of {journey.coverage.days_with_data} days measured by Garmin
            </span>
          </div>
        </Card>
        <EverestClimb everest={journey.everest} />
      </div>
      <div className={page.wideLeft}>
        <Card>
          <CardHeader kicker="The climb so far" title="Cumulative steps" />
          {journey.series.length > 1 ? (
            <LineChart dates={journey.series.map(p => p.date)} format={formatCompact} ariaLabel="Cumulative steps over time"
              series={[{ key: 'steps', label: 'Total steps', color: 'var(--series-7)', values: journey.series.map(p => p.steps) }]} />
          ) : <EmptyState title="Walk a little more to see the curve" />}
        </Card>
        <Card>
          <CardHeader kicker="Fun facts" title="By the numbers" actions={<MethodChip method={journey.methodology} />} />
          <ul className={styles.facts}>
            {journey.fun_facts.map(f => <li key={f.label}><b>{f.value}</b><span>{f.label}</span></li>)}
            {journey.best_day && <li><b>{formatNumber(journey.best_day.steps)}</b><span>Best day · {formatDate(journey.best_day.date, { day: 'numeric', month: 'short', year: 'numeric' })}</span></li>}
          </ul>
        </Card>
      </div>
      <Card>
        <CardHeader kicker="Milestone trail" title="Your route" />
        <ol className={styles.trail}>
          {journey.milestones.map(m => {
            const Icon = BADGE_ICONS[m.icon] ?? Flag
            return (
              <li key={m.id} className={m.reached_on ? styles.trailDone : undefined}>
                <span className={styles.trailIcon}>{m.reached_on ? <Icon size={16} /> : <Lock size={14} />}</span>
                <div>
                  <b>{m.name}</b>
                  <span className={page.muted}>{formatCompact(m.steps)} steps</span>
                </div>
                <span className={styles.trailDate}>
                  {m.reached_on ? `Reached ${formatDate(m.reached_on, { day: 'numeric', month: 'short', year: 'numeric' })}`
                    : m.eta ? `≈ ${formatDate(m.eta, { month: 'short', year: 'numeric' })}` : `${formatCompact(m.remaining_steps)} to go`}
                </span>
              </li>
            )
          })}
        </ol>
      </Card>
    </>
  )
}

function prevSteps(milestones, next) {
  const index = milestones.findIndex(m => m.id === next.id)
  return index > 0 ? milestones[index - 1].steps : 0
}

function BadgeShelf({ badges }) {
  return (
    <ul className={styles.badges}>
      {badges.map(b => {
        const Icon = BADGE_ICONS[b.icon] ?? Award
        return (
          <li key={b.id} className={b.earned ? styles.badgeEarned : styles.badgeLocked} title={b.description}>
            <span className={styles.badgeIcon}>
              <Ring value={b.progress} size={58} stroke={4} color={b.earned ? 'var(--series-4)' : 'var(--muted)'} label={`${b.title}: ${Math.round(b.progress * 100)}%`}>
                <Icon size={20} />
              </Ring>
            </span>
            <b>{b.title}</b>
            <span className={styles.badgeDesc}>{b.description}</span>
            <span className={styles.badgeMeta}>{b.earned ? formatDate(b.earned_on, { day: 'numeric', month: 'short', year: 'numeric' }) : `${Math.round(b.progress * 100)}%`}</span>
          </li>
        )
      })}
    </ul>
  )
}
