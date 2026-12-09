import { useState } from 'react'
import { Activity } from 'lucide-react'
import { useAiHealth } from '../../api/hooks.js'
import { Card, CardHeader, ErrorState, Segmented, Skeleton, Stat } from '../../components/ui/index.jsx'
import page from '../page.module.css'
import styles from './settings.module.css'

const WINDOWS = [[7, '7d'], [30, '30d'], [90, '90d']]

const seconds = ms => (ms == null ? '—' : (ms / 1000).toFixed(1))
const percent = rate => (rate == null ? '—' : Math.round(rate * 100))
const tokens = value => (value == null ? '—' : Math.round(value))

/** How Ask Signal is doing, from its local logs: speed, verified numbers, repairs and your thumbs up/down. */
export function AiHealthCard() {
  const [days, setDays] = useState(7)
  const health = useAiHealth(days)
  const h = health.data
  return (
    <Card id="ai-health">
      <CardHeader kicker="AI" title="AI health" actions={<Activity size={16} />} />
      <div className={page.stackLg}>
        <Segmented label="Window" options={WINDOWS} value={days} onChange={setDays} />
        {health.isPending ? <Skeleton height={160} /> : health.isError ? <ErrorState error={health.error} onRetry={health.refetch} />
          : !h?.questions ? <p className={page.small}>No questions in the last {days} days. Ask Signal something and its speed and accuracy show up here.</p>
            : <HealthBody h={h} />}
      </div>
    </Card>
  )
}

function HealthBody({ h }) {
  const { up, down, up_rate: upRate } = h.feedback
  return (
    <>
      <div className={styles.kpis}>
        <Stat small label="Questions" value={h.questions} hint={h.small_talk ? `${h.small_talk} small talk` : null} />
        <Stat small label="Latency p50 · p95" value={`${seconds(h.latency_p50_ms)} · ${seconds(h.latency_p95_ms)}`} unit="s" />
        <Stat small label="Numbers verified" value={percent(h.verified_rate)} unit="%" />
        <Stat small label="Needed a repair" value={percent(h.repair_rate)} unit="%" />
        <Stat small label="Writing speed" value={tokens(h.tokens_per_s)} unit="tok/s" />
        <Stat small label="Thumbs up" value={percent(upRate)} unit="%" hint={`${up} up · ${down} down`} />
      </div>
      {h.by_model.length > 0 && (
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <caption className={page.muted}>By model</caption>
            <thead>
              <tr><th scope="col">Model</th><th scope="col">Questions</th><th scope="col">p50 s</th><th scope="col">Verified</th><th scope="col">tok/s</th><th scope="col">Up / down</th></tr>
            </thead>
            <tbody>
              {h.by_model.map(m => (
                <tr key={`${m.provider}/${m.model}`}>
                  <th scope="row">{m.model}<span className={page.muted}> · {m.provider}</span></th>
                  <td>{m.questions}</td>
                  <td>{seconds(m.latency_p50_ms)}</td>
                  <td>{percent(m.verified_rate)}%</td>
                  <td>{tokens(m.tokens_per_s)}</td>
                  <td>{m.up} / {m.down}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {h.by_prompt_version.length > 1 && (
        <p className={page.small}>Prompt versions: {h.by_prompt_version.map(p => `${p.prompt_version} (${p.questions}, ${percent(p.verified_rate)}% verified)`).join(' · ')}</p>
      )}
      {h.memory && (h.memory.examples > 0 || h.memory.used_rate > 0) && (
        <p className={page.small}>
          Learned examples: {h.memory.examples} stored, used in {percent(h.memory.used_rate)}% of answers.
          Thumbs up {percent(h.memory.with_memory.up_rate)}% with them · {percent(h.memory.without_memory.up_rate)}% without.
        </p>
      )}
      {h.recent_down.length > 0 && (
        <div className={page.stack}>
          <b className={page.small}>Recent thumbs down</b>
          <ul className={page.list}>
            {h.recent_down.map((d, i) => (
              <li key={d.answer_id ?? i}>
                <span style={{ flex: 1, minWidth: 0 }}>{d.question ?? 'Question hidden'}</span>
                <span className={page.muted}>{d.model}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className={page.note}>From Ask Signal's local logs (<code>backend/logs/ask_timings.jsonl</code> and <code>ask_feedback.jsonl</code>). Writing speed is output tokens per second of generation, reported by Ollama.</p>
    </>
  )
}
