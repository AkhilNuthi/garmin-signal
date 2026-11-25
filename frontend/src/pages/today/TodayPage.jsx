import { Link } from 'react-router-dom'
import { ArrowDownRight, ArrowRight, ArrowUpRight, Award, Battery, Flame, Footprints, Globe, Minus, Moon, PenLine, Zap } from 'lucide-react'
import { useToday } from '../../api/hooks.js'
import { ActivityCard } from '../../components/activity/ActivityCard.jsx'
import { ShareBar } from '../../components/charts/ShareBar.jsx'
import { Legend } from '../../components/charts/Tooltip.jsx'
import { READINESS_TONE, SLEEP_STAGES } from '../../components/readiness.js'
import { SportIcon } from '../../components/sport/SportIcon.jsx'
import { Card, CardHeader, EmptyState, ErrorState, InfoTip, MethodChip, Pill, ProgressBar, Ring, Skeleton } from '../../components/ui/index.jsx'
import { WEEKDAYS_SHORT, todayISO } from '../../lib/dates.js'
import { formatCompact, formatDate, formatHours, formatKm, formatNumber, formatRelativeDay } from '../../lib/format.js'
import page from '../page.module.css'
import styles from './today.module.css'
import { useNewGroundToast } from './useNewGroundToast.js'
import { WeeklyReportCard } from './WeeklyReportCard.jsx'

function greeting() {
  const hour = new Date().getHours()
  return hour < 5 ? 'Up late' : hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
}

export default function TodayPage() {
  const query = useToday()
  useNewGroundToast(query.data?.explorer_latest)
  return (
    <div className={page.page}>
      <header className={page.header}>
        <div>
          <div className={page.eyebrow}>{formatDate(todayISO(), { weekday: 'long', day: 'numeric', month: 'long' })}</div>
          <h2 className={page.title}>{greeting()}.</h2>
          <p className={page.subtitle}>Your body, your training and your journey — at a glance.</p>
        </div>
        {query.data?.as_of?.wellness && query.data.as_of.wellness !== query.data.date && (
          <Pill tone="warn" dot="var(--status-warning)">Wellness data from {formatRelativeDay(query.data.as_of.wellness)}</Pill>
        )}
      </header>
      {query.isPending ? <TodaySkeleton /> : query.isError ? <ErrorState error={query.error} onRetry={query.refetch} /> : <TodayContent data={query.data} />}
    </div>
  )
}

function TodaySkeleton() {
  return (
    <>
      <div className={page.grid3}><Skeleton height={230} /><Skeleton height={230} /><Skeleton height={230} /></div>
      <div className={page.grid3}><Skeleton height={200} /><Skeleton height={200} /><Skeleton height={200} /></div>
    </>
  )
}

function TodayContent({ data }) {
  return (
    <>
      <div className={page.grid3}>
        <ReadinessCard readiness={data.readiness} />
        <StepsCard steps={data.steps} journey={data.journey} />
        <BatteryCard battery={data.body_battery} />
      </div>
      <div className={page.grid3}>
        <SleepCard sleep={data.sleep} />
        <IntensityCard intensity={data.intensity_week} />
        <StreakCard streaks={data.streaks} badge={data.latest_badge} badgeCount={data.badges_earned} />
      </div>
      <WeekStrip week={data.week} />
      <div className={page.wideLeft}>
        <Card>
          <CardHeader kicker="Latest session" title="Last activity" actions={<Link className={styles.link} to="/training">All training <ArrowRight size={13} /></Link>} />
          {data.latest_activity ? <ActivityCard activity={data.latest_activity} /> : <EmptyState icon={Footprints} title="No activities yet">Sync your Garmin to see your sessions here.</EmptyState>}
        </Card>
        <ObservationsCard observations={data.observations} method={data.observations_methodology} />
      </div>
      <WeeklyReportCard />
      <ExpeditionTeaser journey={data.journey} />
    </>
  )
}

function ReadinessCard({ readiness }) {
  if (!readiness) {
    return (
      <Card>
        <CardHeader kicker="Signal readiness" title="How ready are you?" />
        <EmptyState icon={Zap} title="Not enough recovery data">Readiness needs at least two of HRV, sleep score, resting HR or Body Battery.</EmptyState>
      </Card>
    )
  }
  const tone = READINESS_TONE[readiness.label]
  const Icon = tone.icon
  return (
    <Card>
      <CardHeader kicker="Signal readiness" title="How ready are you?" actions={
        <>
          <MethodChip method={readiness.methodology} />
          <InfoTip label="How readiness is calculated">
            Signal's own estimate (not Garmin Training Readiness): your 7-day HRV and today's resting HR against your own 60-day normal range, sleep score and duration, and Body Battery peak, weighted and shown below. Not medical advice.
          </InfoTip>
        </>
      } />
      <div className={styles.readiness}>
        <Ring value={readiness.score / 100} size={124} stroke={11} color={tone.color} label={`Readiness ${readiness.score} of 100, ${readiness.label}`}>
          <span className={styles.ringNumber}>{readiness.score}</span>
          <span className={styles.ringLabel}><Icon size={12} /> {readiness.label}</span>
        </Ring>
        <ul className={styles.components}>
          {readiness.components.map(c => (
            <li key={c.key} title={c.reference}>
              <span>{c.label}</span>
              <b className="num">{c.value}{c.unit && <small> {c.unit}</small>}</b>
              <ProgressBar value={c.score / 100} height={4} color="var(--ink-2)" label={`${c.label} score ${c.score}`} />
            </li>
          ))}
        </ul>
      </div>
    </Card>
  )
}

function StepsCard({ steps, journey }) {
  const pct = steps ? steps.value / steps.goal : 0
  const isToday = steps?.date === todayISO()
  return (
    <Card>
      <CardHeader kicker={isToday || !steps ? 'Steps today' : `Steps · ${formatRelativeDay(steps.date)}`} title="Keep moving" />
      {steps ? (
        <div className={styles.readiness}>
          <Ring value={pct} size={124} stroke={11} label={`${steps.value} of ${steps.goal} steps`}>
            <span className={styles.ringNumber}>{formatCompact(steps.value)}</span>
            <span className={styles.ringLabel}>of {formatCompact(steps.goal)}</span>
          </Ring>
          <div className={page.stack}>
            <div><span className={page.muted}>Distance</span><div className={styles.big}>{formatKm(steps.distance_m)}</div></div>
            <div className={page.small}>
              {pct >= 1 ? <><Flame size={13} className={styles.flame} /> Goal smashed — {Math.round(pct * 100)}%</> : `${formatNumber(steps.goal - steps.value)} steps to go`}
            </div>
            {journey.configured && (
              <Link to="/expedition" className={styles.link}><Globe size={13} /> {(journey.earth_progress * 100).toFixed(2)}% around the Earth</Link>
            )}
          </div>
        </div>
      ) : <EmptyState icon={Footprints} title="No step data yet" />}
    </Card>
  )
}

function BatteryCard({ battery }) {
  return (
    <Card>
      <CardHeader kicker={battery ? `Body Battery · ${formatRelativeDay(battery.date)}` : 'Body Battery'} title="Energy reserve" />
      {battery?.high != null ? (
        <div className={page.stackLg}>
          <div className={styles.batteryRow}>
            <Battery size={22} className={styles.batteryIcon} />
            <div>
              <div className={styles.big}>{battery.high}<small> peak</small></div>
              <div className={page.muted}>Low of {battery.low ?? '—'}</div>
            </div>
          </div>
          <div className={styles.batteryTrack} role="img" aria-label={`Body Battery ranged from ${battery.low} to ${battery.high}`}>
            <span style={{ left: `${battery.low ?? 0}%`, width: `${battery.high - (battery.low ?? 0)}%` }} />
          </div>
          <div className={page.between}>
            <span className={page.small}>+{battery.charged ?? '—'} charged</span>
            <span className={page.small}>−{battery.drained ?? '—'} drained</span>
          </div>
        </div>
      ) : <EmptyState icon={Battery} title="No Body Battery data" />}
    </Card>
  )
}

function SleepCard({ sleep }) {
  return (
    <Card>
      <CardHeader kicker={sleep ? `Sleep · ${formatRelativeDay(sleep.date)}` : 'Sleep'} title="Last night" actions={<Link className={styles.link} to="/recovery">Trends <ArrowRight size={13} /></Link>} />
      {sleep ? (
        <div className={page.stackLg}>
          <div className={page.between}>
            <div>
              <div className={styles.big}>{formatHours(sleep.seconds)}</div>
              <div className={page.muted}>{sleep.need_minutes ? `Need ≈ ${formatHours(sleep.need_minutes * 60)}` : 'Time asleep'}</div>
            </div>
            {sleep.score != null && (
              <div className={styles.scoreBadge}>
                <Moon size={13} /> <b>{Math.round(sleep.score)}</b>
                <span>{sleep.qualifier ? sleep.qualifier.toLowerCase() : 'score'}</span>
              </div>
            )}
          </div>
          <ShareBar ariaLabel="Sleep stages" parts={SLEEP_STAGES.map(s => ({ ...s, value: sleep.stages[s.key] || 0 }))} format={v => formatHours(v)} />
          <Legend items={SLEEP_STAGES.filter(s => sleep.stages[s.key]).map(s => ({ label: `${s.label} ${formatHours(sleep.stages[s.key])}`, color: s.color }))} />
        </div>
      ) : <EmptyState icon={Moon} title="No sleep recorded" />}
    </Card>
  )
}

function IntensityCard({ intensity }) {
  const pct = intensity.goal ? intensity.weighted / intensity.goal : 0
  return (
    <Card>
      <CardHeader kicker="This week" title="Intensity minutes" actions={<MethodChip method={intensity.methodology} />} />
      <div className={styles.readiness}>
        <Ring value={pct} size={112} stroke={10} color="var(--series-2)" label={`${intensity.weighted} of ${intensity.goal} intensity minutes`}>
          <span className={styles.ringNumber}>{intensity.weighted}</span>
          <span className={styles.ringLabel}>of {intensity.goal}</span>
        </Ring>
        <div className={page.stack}>
          <div><span className={page.muted}>Moderate</span><div className={styles.mid}>{intensity.moderate} min</div></div>
          <div><span className={page.muted}>Vigorous ×2</span><div className={styles.mid}>{intensity.vigorous} min</div></div>
        </div>
      </div>
    </Card>
  )
}

function StreakCard({ streaks, badge, badgeCount }) {
  const step = streaks.step_goal
  return (
    <Card className={styles.streakCard}>
      <CardHeader kicker="Momentum" title="Streaks" />
      <div className={styles.streakHero}>
        <Flame size={34} className={step.current ? styles.flameLit : styles.flameOut} aria-hidden="true" />
        <div>
          <div className={styles.big}>{step.current}<small> day{step.current === 1 ? '' : 's'}</small></div>
          <div className={page.muted}>step-goal streak · best {step.longest}</div>
        </div>
      </div>
      <div className={page.between}>
        <span className={page.small}>Active-day streak <b>{streaks.active_days.current}</b></span>
        <span className={page.small}>Journal <b>{streaks.journal.current}</b></span>
      </div>
      {badge && (
        <Link to="/expedition#badges" className={styles.badgeLink}>
          <Award size={16} className={styles.flame} /><span><b>{badge.title}</b> · {badgeCount} badges earned</span><ArrowRight size={13} />
        </Link>
      )}
    </Card>
  )
}

function WeekStrip({ week }) {
  return (
    <Card>
      <CardHeader kicker="This week" title="Your week so far" actions={<Link className={styles.link} to="/journal">Open journal <ArrowRight size={13} /></Link>} />
      <ol className={styles.week}>
        {week.map((day, i) => (
          <li key={day.date} className={day.is_future ? styles.future : day.date === todayISO() ? styles.today : undefined}>
            <Link to={`/journal?day=${day.date}`} className={styles.weekDay} aria-label={`Open ${formatDate(day.date, { weekday: 'long' })} in the journal`}>
              <span className={styles.weekName}>{WEEKDAYS_SHORT[i]}</span>
              <span className={styles.weekNumber}>{Number(day.date.slice(8))}</span>
              <span className={styles.weekSports}>
                {day.sports.length ? day.sports.slice(0, 3).map(s => <SportIcon key={s} sport={s} size={14} />) : <i className={styles.restDot} />}
              </span>
              <span className={styles.weekMarks}>
                {day.step_goal_met && <span className={styles.goalMark} title="Step goal met">✓</span>}
                {day.has_entry && <PenLine size={11} aria-label="Journal entry" />}
              </span>
            </Link>
          </li>
        ))}
      </ol>
    </Card>
  )
}

function ObservationsCard({ observations, method }) {
  const icons = { up: ArrowUpRight, down: ArrowDownRight, flat: Minus }
  return (
    <Card>
      <CardHeader kicker="Last 7 days vs prior 7" title="What changed" actions={<MethodChip method={method} />} />
      {observations.length ? (
        <ul className={page.list}>
          {observations.map(o => {
            const Icon = icons[o.direction] ?? Minus
            return (
              <li key={o.title}>
                <span className={styles.obsIcon}><Icon size={15} /></span>
                <div><b className={styles.obsTitle}>{o.title}</b><div className={page.muted}>{o.detail}</div></div>
              </li>
            )
          })}
        </ul>
      ) : <EmptyState title="Two weeks of data needed">Come back after a fortnight of syncing to compare weeks.</EmptyState>}
      <p className={page.note} style={{ marginTop: 10 }}>Observed changes, not causes — sleep and HRV move with life outside training too.</p>
    </Card>
  )
}

function ExpeditionTeaser({ journey }) {
  const next = journey.next_milestone
  return (
    <Link to="/expedition" className={styles.teaser}>
      <div className={styles.teaserText}>
        <span className={styles.teaserKicker}>The Expedition</span>
        <b>{journey.configured ? `${formatCompact(journey.steps)} steps · ${formatKm(journey.distance_m, 0)} travelled` : 'Start your walk around the Earth'}</b>
        <span>{journey.configured && next ? `Next: ${next.name} in ${formatCompact(next.remaining_steps)} steps` : 'Set your watch start date to count every step you have taken.'}</span>
      </div>
      <div className={styles.teaserBar}>
        <ProgressBar value={journey.earth_progress} height={10} color="var(--accent)" label="Progress around the Earth" />
        <span>{(journey.earth_progress * 100).toFixed(2)}% of 50M steps</span>
      </div>
      <ArrowRight size={18} />
    </Link>
  )
}
