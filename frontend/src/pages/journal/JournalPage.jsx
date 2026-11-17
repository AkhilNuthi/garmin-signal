import { useCallback, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react'
import { useHeatmap, useJournalMonth } from '../../api/hooks.js'
import { CalendarHeatmap, HeatmapScale } from '../../components/charts/CalendarHeatmap.jsx'
import { SportDot } from '../../components/sport/SportIcon.jsx'
import { Button, Card, CardHeader, Drawer, ErrorState, Segmented, Skeleton } from '../../components/ui/index.jsx'
import { addMonths, monthOf, todayISO } from '../../lib/dates.js'
import { formatCompact, formatDate, formatDuration, formatNumber } from '../../lib/format.js'
import page from '../page.module.css'
import { DayPanel } from './DayPanel.jsx'
import { LAYERS } from './journalMeta.js'
import { MonthCalendar } from './MonthCalendar.jsx'
import styles from './journal.module.css'

const HEATMAP_METRICS = [['minutes', 'Active minutes'], ['load', 'Training load'], ['steps', 'Steps']]

export default function JournalPage() {
  const [params, setParams] = useSearchParams()
  const today = todayISO()
  const selectedDay = params.get('day')
  const month = params.get('month') ?? (selectedDay ? monthOf(selectedDay) : monthOf(today))
  const [layer, setLayer] = useState('training')
  const [metric, setMetric] = useState('minutes')
  const monthQuery = useJournalMonth(month)
  const heatmap = useHeatmap(metric)

  const update = useCallback(next => {
    const merged = new URLSearchParams(params)
    Object.entries(next).forEach(([k, v]) => (v ? merged.set(k, v) : merged.delete(k)))
    setParams(merged, { replace: true })
  }, [params, setParams])

  const selectDay = useCallback(day => update({ day, month: monthOf(day) }), [update])
  const canGoForward = month < monthOf(today)
  const label = formatDate(`${month}-01`, { month: 'long', year: 'numeric' })

  return (
    <div className={`${page.page} ${styles.notebook}`} data-zone="journal">
      <header className={page.header}>
        <div>
          <div className={page.eyebrow}>Athlete's journal</div>
          <h2 className={`${page.title} ${styles.serifTitle}`}>{label}</h2>
          <p className={page.subtitle}>Every session, every night, every note — one page per day.</p>
        </div>
        <div className={page.controls}>
          <Button iconOnly icon={ChevronLeft} aria-label="Previous month" onClick={() => update({ month: addMonths(month, -1), day: null })} />
          <Button icon={CalendarDays} onClick={() => update({ month: monthOf(today), day: null })} disabled={month === monthOf(today)}>This month</Button>
          <Button iconOnly icon={ChevronRight} aria-label="Next month" onClick={() => update({ month: addMonths(month, 1), day: null })} disabled={!canGoForward} />
        </div>
      </header>

      {monthQuery.isError ? <ErrorState error={monthQuery.error} onRetry={monthQuery.refetch} /> : (
        <>
          <MonthSummary summary={monthQuery.data?.summary} loading={monthQuery.isPending} />
          <Card className={styles.paper}>
            <div className={styles.calendarHead}>
              <Segmented label="Calendar overlay" value={layer} onChange={setLayer} options={Object.entries(LAYERS).map(([key, l]) => [key, l.label])} />
              <span className={page.muted}>Tint shows {LAYERS[layer].label.toLowerCase()} · arrow keys move between days</span>
            </div>
            {monthQuery.isPending ? <Skeleton height={520} /> : (
              <MonthCalendar month={month} days={monthQuery.data.days} layer={layer} selected={selectedDay} onSelect={selectDay} today={today} />
            )}
          </Card>
        </>
      )}

      <Card className={styles.paper}>
        <CardHeader kicker="The long view" title="Your year in training" actions={
          <Segmented label="Heatmap metric" value={metric} onChange={setMetric} options={HEATMAP_METRICS} />
        } />
        {heatmap.isPending ? <Skeleton height={140} /> : heatmap.isError ? <ErrorState error={heatmap.error} /> : (
          <YearHeatmap data={heatmap.data} metric={metric} selected={selectedDay} onSelect={selectDay} />
        )}
      </Card>

      {selectedDay && (
        <Drawer kicker={formatDate(selectedDay, { weekday: 'long' })} title={formatDate(selectedDay, { day: 'numeric', month: 'long', year: 'numeric' })}
          onClose={() => update({ day: null })}>
          <DayPanel day={selectedDay} onNavigate={selectDay} />
        </Drawer>
      )}
    </div>
  )
}

function MonthSummary({ summary, loading }) {
  if (loading || !summary) return <Skeleton height={74} />
  const items = [
    ['Active days', summary.active_days],
    ['Sessions', summary.sessions],
    ['Training', formatDuration(summary.training_seconds)],
    ['Run distance', `${formatNumber(summary.run_km, 1)} km`],
    ['Steps', formatCompact(summary.steps)],
    ['Step-goal days', summary.step_goal_days],
    ['Avg sleep score', summary.avg_sleep_score ?? '—'],
    ['Journal entries', summary.entries],
  ]
  return (
    <div className={styles.summary}>
      {items.map(([label, value]) => (
        <div key={label} className={styles.summaryItem}><span>{label}</span><b className="num">{value}</b></div>
      ))}
      {summary.sports.length > 0 && (
        <div className={styles.summarySports}>
          {summary.sports.map(s => <span key={s.sport}><SportDot sport={s.sport} /> {s.sport} ×{s.sessions}</span>)}
        </div>
      )}
    </div>
  )
}

function YearHeatmap({ data, metric, selected, onSelect }) {
  const format = useMemo(() => ({
    minutes: v => (v ? `${Math.round(v)} min` : 'Rest'),
    load: v => (v ? `${Math.round(v)} load` : 'Rest'),
    steps: v => (v ? `${formatNumber(v)} steps` : 'No data'),
  })[metric], [metric])
  const total = data.days.reduce((s, d) => s + d.value, 0)
  const active = data.days.filter(d => d.value > 0).length
  return (
    <div className={page.stack}>
      <CalendarHeatmap days={data.days} max={data.max} format={format} onSelect={onSelect} selected={selected}
        ariaLabel={`Year heatmap of ${metric}: ${active} of ${data.days.length} days with activity`} />
      <div className={page.between}>
        <span className={page.small}>
          {metric === 'steps' ? `${formatCompact(total)} steps` : metric === 'minutes' ? `${formatNumber(total / 60)} hours` : `${formatCompact(total)} total load`} across {active} days
        </span>
        <HeatmapScale />
      </div>
    </div>
  )
}
