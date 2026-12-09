import { GraduationCap, Trash2 } from 'lucide-react'
import { useAskMemory, useForgetAllExamples, useForgetExample, useLlmStatus, useSavePreferences } from '../../api/hooks.js'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { Button, Card, CardHeader, ErrorState, Pill, Skeleton } from '../../components/ui/index.jsx'
import page from '../page.module.css'

const call = c => `${c.tool}(${Object.entries(c.args).map(([k, v]) => `${k}=${v}`).join(', ')})`

/** What Ask Signal learned from your thumbs up: the lookups behind good answers, reused for similar questions. */
export function LearnedExamplesCard({ settings }) {
  const status = useLlmStatus()
  const live = status.data?.feedback !== false  // a public demo neither rates nor learns
  const memory = useAskMemory(live)
  const save = useSavePreferences()
  const forget = useForgetExample()
  const forgetAll = useForgetAllExamples()
  const { notify } = useToast()
  const onError = e => notify(e.message, 'error')
  if (!live) return null
  const enabled = settings.assistant?.memory_enabled ?? false
  const m = memory.data
  const toggle = event => save.mutate({ ask_memory_enabled: event.target.checked }, {
    onSuccess: r => notify(r.assistant?.memory_enabled ? 'Learned examples on' : 'Learned examples off'), onError,
  })
  return (
    <Card id="learned-examples">
      <CardHeader kicker="AI" title={`Learned examples${m ? ` (${m.count})` : ''}`} actions={<GraduationCap size={16} />} />
      <div className={page.stackLg}>
        <label className={page.row}>
          <input type="checkbox" checked={enabled} onChange={toggle} disabled={save.isPending} />
          <span>Use them when answering similar questions</span>
        </label>
        <p className={page.small}>
          When you give an answer a thumbs up, Signal remembers which lookups produced it (never the answer or its numbers) and shows
          them to the model as a guide next time you ask something similar. A thumbs down with a comment lets you try again with that
          hint, and a thumbs up on the retry saves the corrected lookups. Kept on this computer only.
        </p>
        {memory.isPending ? <Skeleton height={80} /> : memory.isError ? <ErrorState error={memory.error} onRetry={memory.refetch} />
          : !m.count ? <p className={page.small}>Nothing learned yet. Rate a good answer on the Ask page with a thumbs up.</p> : (
            <>
              <ul className={page.list}>
                {m.examples.map(e => (
                  <li key={e.id}>
                    <span style={{ flex: 1, minWidth: 0 }}>
                      {e.phrasings[e.phrasings.length - 1]}
                      <br /><code className={page.muted}>{e.tools.map(call).join('; ')}</code>
                    </span>
                    {e.source === 'corrected' && <Pill tone="good">Corrected</Pill>}
                    <Button size="small" variant="ghost" iconOnly icon={Trash2} aria-label={`Forget "${e.phrasings[e.phrasings.length - 1]}"`}
                      disabled={forget.isPending} onClick={() => forget.mutate(e.id, { onSuccess: () => notify('Example forgotten'), onError })} />
                  </li>
                ))}
              </ul>
              <div className={page.row}>
                <Button size="small" variant="ghost" icon={Trash2} disabled={forgetAll.isPending}
                  onClick={() => forgetAll.mutate(undefined, { onSuccess: () => notify('All examples forgotten'), onError })}>Forget all</Button>
              </div>
            </>
          )}
      </div>
    </Card>
  )
}
