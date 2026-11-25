import { useState } from 'react'
import { CheckCircle2, Copy, NotebookPen, RefreshCw } from 'lucide-react'
import { useRegenerateReport, useWeeklyReports } from '../../api/hooks.js'
import { useMode } from '../../app/providers/ModeProvider.jsx'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { MiniMarkdown } from '../../components/MiniMarkdown.jsx'
import { Button, Card, CardHeader, EmptyState, ErrorState, Pill, Skeleton } from '../../components/ui/index.jsx'
import { formatDate } from '../../lib/format.js'
import page from '../page.module.css'
import styles from './today.module.css'

function weekLabel(start) {
  const end = new Date(`${start}T00:00:00`)
  end.setDate(end.getDate() + 6)
  const endISO = `${end.getFullYear()}-${String(end.getMonth() + 1).padStart(2, '0')}-${String(end.getDate()).padStart(2, '0')}`
  return `${formatDate(start, { day: 'numeric', month: 'short' })} – ${formatDate(endISO, { day: 'numeric', month: 'short' })}`
}

function lastMonday() {
  const d = new Date()
  d.setDate(d.getDate() - ((d.getDay() + 6) % 7) - 7)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

/** Last week's report: written from facts by the local model (or Claude, if chosen), or a template. */
export function WeeklyReportCard() {
  const query = useWeeklyReports()
  const regenerate = useRegenerateReport()
  const { isDemo } = useMode()
  const { notify } = useToast()
  const [index, setIndex] = useState(0)
  const items = query.data?.items ?? []
  const report = items[index]

  const write = () => regenerate.mutate({ weekStart: report?.week_start ?? lastMonday() }, {
    onSuccess: r => { setIndex(0); notify(r.generator === 'template' ? 'Report written from the template' : 'Report written') },
    onError: e => notify(e.message, 'error'),
  })
  const copy = () => navigator.clipboard?.writeText(report.body_md).then(() => notify('Report copied'))

  const generator = !report ? null : report.generator === 'template'
    ? <Pill>Template</Pill>
    : <Pill tone="good" title="Every number was checked against the week's facts"><CheckCircle2 size={11} /> {report.generator.split(':').slice(1).join(':')} · verified</Pill>

  return (
    <Card>
      <CardHeader kicker="Weekly report" title={report ? weekLabel(report.week_start) : 'Last week'} actions={generator} />
      {query.isPending ? <Skeleton height={160} /> : query.isError ? <ErrorState error={query.error} onRetry={query.refetch} /> : !report ? (
        <EmptyState icon={NotebookPen} title="No report yet" action={!isDemo && <Button size="small" icon={RefreshCw} onClick={write} disabled={regenerate.isPending}>{regenerate.isPending ? 'Writing…' : "Write last week's report"}</Button>}>
          A report is written after the first sync each Monday.
        </EmptyState>
      ) : (
        <div className={page.stack}>
          <MiniMarkdown text={report.body_md} className={styles.report} />
          <div className={page.between}>
            <div className={page.row}>
              {items.length > 1 && (
                <select className={styles.weekSelect} aria-label="Week" value={index} onChange={e => setIndex(Number(e.target.value))}>
                  {items.map((r, i) => <option key={r.week_start} value={i}>{weekLabel(r.week_start)}</option>)}
                </select>
              )}
            </div>
            <div className={page.row}>
              <Button size="small" variant="ghost" icon={Copy} onClick={copy}>Copy</Button>
              {!isDemo && <Button size="small" variant="ghost" icon={RefreshCw} onClick={write} disabled={regenerate.isPending}>{regenerate.isPending ? 'Writing…' : 'Rewrite'}</Button>}
            </div>
          </div>
        </div>
      )}
    </Card>
  )
}
