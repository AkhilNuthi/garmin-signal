import { Link } from 'react-router-dom'
import {
  Award, Building2, CalendarCheck, Flag, Flame, Footprints, Globe, Lock, Map, Medal, MoonStar, Mountain, NotebookPen,
  Repeat, Rocket, Shapes, Sunrise, Trophy,
} from 'lucide-react'
import { useAchievements, useJourney } from '../../api/hooks.js'
import { LineChart } from '../../components/charts/LineChart.jsx'
import { Button, Card, CardHeader, EmptyState, ErrorState, MethodChip, ProgressBar, Ring, Skeleton } from '../../components/ui/index.jsx'
import { formatCompact, formatDate, formatKm, formatNumber } from '../../lib/format.js'
import page from '../page.module.css'
import { EverestClimb } from './EverestClimb.jsx'
import { Globe3D } from './Globe3D.jsx'
import styles from './expedition.module.css'

export const BADGE_ICONS = {
  footprints: Footprints, building: Building2, map: Map, flag: Flag, globe: Globe, medal: Medal, 'calendar-check': CalendarCheck,
  trophy: Trophy, shapes: Shapes, repeat: Repeat, sunrise: Sunrise, 'moon-star': MoonStar, flame: Flame, mountain: Mountain,
  'notebook-pen': NotebookPen,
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

function Hero({ journey }) {
  const { totals, earth, milestones } = journey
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
        </div>
        <Globe3D progress={earth.progress} />
      </div>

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
        <span>50M steps ≈ 40,075 km</span>
      </div>
    </section>
  )
}

function JourneyDetails({ journey }) {
  const next = journey.next_milestone
  const landmark = journey.next_landmark
  const passed = journey.landmarks.at(-1)
  return (
    <>
      <div className={page.grid3}>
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
