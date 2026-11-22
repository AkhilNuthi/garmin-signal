import { useDeferredValue, useState } from 'react'
import { ChevronDown, Search, Trophy } from 'lucide-react'
import { useActivities, useWeather } from '../../api/hooks.js'
import { ActivityCard } from '../../components/activity/ActivityCard.jsx'
import { SportIcon } from '../../components/sport/SportIcon.jsx'
import { Button, Card, CardHeader, EmptyState, ErrorState, Pill, Skeleton } from '../../components/ui/index.jsx'
import { formatDate, formatDuration, formatKm, humanizeLabel } from '../../lib/format.js'
import page from '../page.module.css'
import styles from './training.module.css'

const PAGE_SIZE = 15

export function ActivityLog({ days, sport }) {
  const [search, setSearch] = useState('')
  const [pageIndex, setPageIndex] = useState(0)
  const [open, setOpen] = useState(null)
  const q = useDeferredValue(search.trim())
  const query = useActivities({ days, sport: sport || undefined, q: q || undefined, limit: PAGE_SIZE, offset: pageIndex * PAGE_SIZE })
  const weather = useWeather(days)
  const weatherById = Object.fromEntries((weather.data?.activities ?? []).map(w => [w.activity_id, w]))
  const total = query.data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return (
    <Card id="activity-log">
      <CardHeader kicker="Every session" title={`Activity log${total ? ` · ${total}` : ''}`} actions={
        <label className={styles.search}>
          <Search size={14} aria-hidden="true" />
          <input value={search} placeholder="Search name, sport, place" aria-label="Search activities"
            onChange={e => { setSearch(e.target.value); setPageIndex(0) }} />
        </label>
      } />
      {query.isPending ? <Skeleton height={320} /> : query.isError ? <ErrorState error={query.error} onRetry={query.refetch} /> : (
        query.data.items.length === 0 ? <EmptyState title="No activities match" /> : (
          <ul className={styles.log}>
            {query.data.items.map(a => (
              <li key={a.activity_id}>
                <button type="button" className={styles.logRow} aria-expanded={open === a.activity_id} onClick={() => setOpen(open === a.activity_id ? null : a.activity_id)}>
                  <SportIcon sport={a.sport} size={16} />
                  <span className={styles.logName}>
                    <b className={page.truncate}>{a.name}</b>
                    <span className={page.muted}>{formatDate(a.date, { weekday: 'short', day: 'numeric', month: 'short' })}{a.start_time && ` · ${a.start_time}`}</span>
                  </span>
                  <span className={styles.logCell}>{formatDuration(a.duration_seconds)}</span>
                  <span className={styles.logCell}>{a.distance_meters ? formatKm(a.distance_meters, 2) : '—'}</span>
                  <span className={`${styles.logCell} ${styles.hideNarrow}`}>{a.average_hr ? `${Math.round(a.average_hr)} bpm` : '—'}</span>
                  <span className={`${styles.logCell} ${styles.hideNarrow}`}>{a.te_label ? humanizeLabel(a.te_label) : ''}</span>
                  <span className={styles.logFlags}>
                    {a.is_pr && <Trophy size={13} className={styles.trophy} aria-label="Personal record" />}
                    {a.note && <Pill>RPE {a.note.rpe}</Pill>}
                    <ChevronDown size={15} className={open === a.activity_id ? styles.rotated : undefined} />
                  </span>
                </button>
                {open === a.activity_id && <div className={styles.logDetail}><ActivityCard activity={a} weather={weatherById[a.activity_id]} /></div>}
              </li>
            ))}
          </ul>
        )
      )}
      {pages > 1 && (
        <div className={styles.pager}>
          <Button size="small" onClick={() => setPageIndex(p => p - 1)} disabled={pageIndex === 0}>Newer</Button>
          <span className={page.muted}>Page {pageIndex + 1} of {pages}</span>
          <Button size="small" onClick={() => setPageIndex(p => p + 1)} disabled={pageIndex >= pages - 1}>Older</Button>
        </div>
      )}
    </Card>
  )
}
