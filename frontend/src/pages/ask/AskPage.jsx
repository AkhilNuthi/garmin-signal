import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { BookOpen, CheckCircle2, ChevronDown, CircleAlert, RotateCcw, SendHorizontal, Sparkles, ThumbsDown, ThumbsUp, TriangleAlert } from 'lucide-react'
import { useAskFeedback, useAskStream, useLlmStatus } from '../../api/hooks.js'
import { useMode } from '../../app/providers/ModeProvider.jsx'
import { MiniMarkdown } from '../../components/MiniMarkdown.jsx'
import { Button, Card, Pill, inputClass } from '../../components/ui/index.jsx'
import page from '../page.module.css'
import styles from './ask.module.css'

const SUGGESTIONS = [
  'How did I sleep last week compared with the week before?',
  'Is my HRV different the day after I tag work stress?',
  "What's my average resting heart rate over the last 90 days?",
  'How many runs did I do in the last 4 weeks?',
  'Does heat slow me down?',
]

const HISTORY_ITEMS = 12  // the API's limit: 6 questions and their answers

/** Earlier lookups travel with each answer (scalar arguments only), so "and the week before?" can repeat them. */
function historySources(sources = []) {
  return sources.filter(s => s.ok).slice(0, 8).map(({ tool, args = {} }) => ({
    tool,
    args: Object.fromEntries(Object.entries(args).filter(([k, v]) => k.length <= 40 && (v === null || ['number', 'boolean'].includes(typeof v)
      || (typeof v === 'string' && v.length <= 80))).slice(0, 10)),
  }))
}

function conversationHistory(turns) {
  return turns.flatMap(t => (t.result
    ? [{ role: 'user', text: t.question }, { role: 'assistant', text: t.result.answer.slice(0, 2000), sources: historySources(t.result.sources) }]
    : [])).slice(-HISTORY_ITEMS)
}

export default function AskPage() {
  const { mode } = useMode()
  return <AskConversation key={mode} />  // a new data mode starts a new conversation
}

function AskConversation() {
  const { isDemo } = useMode()
  const status = useLlmStatus()
  const ask = useAskStream()
  const [question, setQuestion] = useState('')
  const [turns, setTurns] = useState([])
  const end = useRef(null)

  const last = turns[turns.length - 1]
  useEffect(() => { end.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' }) }, [turns.length, ask.isPending, last?.text?.length])

  // A retry asks the same question again with the person's hint, in the conversation as it was before the wrong answer.
  const send = (text, retry = null) => {
    const q = text.trim()
    if (!q || ask.isPending) return
    const history = conversationHistory(retry ? turns.slice(0, retry.index) : turns)
    setTurns(ts => [...ts, { question: q, text: '', lookups: [], hint: retry?.hint }])
    setQuestion('')
    const update = change => setTurns(ts => ts.map((t, i) => (i === ts.length - 1 ? { ...t, ...change(t) } : t)))
    const onEvent = event => {
      if (event.type === 'text') update(t => ({ text: t.text + event.delta, draft: '' }))
      // While numbers are re-checked, keep the first draft on screen (dimmed) instead of blanking it.
      else if (event.type === 'reset') update(t => ({ text: '', checking: event.reason === 'checking', draft: event.reason === 'checking' ? t.text : '' }))
      else if (event.type === 'tool') update(t => ({ lookups: [...t.lookups, event.tool] }))
      else if (event.type === 'done') update(() => ({ result: event.result }))
      else if (event.type === 'error') update(() => ({ error: new Error(event.detail) }))
    }
    ask.mutate({ question: q, history, onEvent, hint: retry?.hint, retryOf: retry?.answerId }, { onError: error => update(() => ({ error })) })
  }

  const s = status.data
  return (
    <div className={page.page}>
      <header className={page.header}>
        <div>
          <div className={page.eyebrow}>Ask Signal</div>
          <h2 className={page.title}>Ask your data.</h2>
          <p className={page.subtitle}>
            Plain-English questions about {isDemo ? 'the demo athlete' : 'your sleep, recovery, training and journal'}. Every number in an answer is checked
            against the data it came from.
          </p>
        </div>
        {s && <ProviderPill status={s} />}
      </header>

      {s?.privacy === 'sent_to_anthropic' && (
        <div className={styles.banner}><CircleAlert size={15} /> Answers come from Claude: your question and the numbers that answer it are sent to Anthropic.</div>
      )}
      {s && (s.privacy === null || s.error) && (
        <div className={styles.banner}><TriangleAlert size={15} /> <span>{s.error || 'AI features are off.'} <Link to="/settings#assistant">Open settings</Link></span></div>
      )}

      <Card className={styles.chat}>
        {turns.length === 0 && (
          <div className={styles.empty}>
            <Sparkles size={20} />
            <b>Try one of these</b>
            <div className={styles.suggestions}>
              {SUGGESTIONS.map(text => <button key={text} type="button" className={styles.suggestion} onClick={() => send(text)}>{text}</button>)}
            </div>
          </div>
        )}
        {turns.map((t, i) => (
          <TurnView key={i} turn={t} feedback={s?.feedback !== false} onFollowUp={i === turns.length - 1 && !ask.isPending ? send : null}
            onRetry={ask.isPending ? null : hint => send(t.question, { hint, answerId: t.result.answer_id, index: i })} />
        ))}
        <div ref={end} />
        <form className={styles.composer} onSubmit={e => { e.preventDefault(); send(question) }}>
          <input className={inputClass} value={question} maxLength={500} placeholder="Ask about your sleep, HRV, training, steps or journal…"
            aria-label="Your question" onChange={e => setQuestion(e.target.value)} disabled={ask.isPending} />
          <Button type="submit" variant="primary" icon={SendHorizontal} disabled={ask.isPending || !question.trim()}>
            {ask.isPending ? 'Thinking…' : 'Ask'}
          </Button>
        </form>
      </Card>
      <p className={page.note}>Signal shows associations in your own data, not causes, and it isn't medical advice.</p>
    </div>
  )
}

/** Which model answers, and how much memory a local one holds; links to Settings → AI assistants to change or free it. */
function ProviderPill({ status }) {
  const label = status.privacy === null ? 'Ask is off'
    : status.privacy === 'local' ? `Local · ${status.model}${status.loaded ? ` · ${(status.size_bytes / 1e9).toFixed(1)} GB loaded` : ''}`
      : `Claude · ${status.model}`
  return (
    <Link to="/settings#assistant" className={styles.pillLink} title="AI assistant settings">
      {status.privacy === null ? <Pill>{label}</Pill>
        : <Pill tone={status.privacy === 'local' ? 'good' : 'warn'} dot={status.reachable && !status.error ? 'var(--status-good)' : 'var(--status-warning)'}>{label}</Pill>}
    </Link>
  )
}

function TurnView({ turn, feedback, onFollowUp, onRetry }) {
  const { question, result, error, text, lookups = [], checking, draft, hint } = turn
  const status = checking ? 'Double-checking the numbers…'
    : lookups.length ? `Looking up ${lookups[lookups.length - 1].replace(/_/g, ' ')}…` : 'Looking through your data…'
  return (
    <div className={styles.turn}>
      <div className={styles.question}>{question}</div>
      {hint && <div className={`${page.small} ${page.muted}`}>Trying again with your hint: “{hint}”</div>}
      {!result && !error && (text || draft) && (
        <div className={`${styles.answer} ${text ? '' : styles.draft}`}><MiniMarkdown text={text || draft} className={styles.markdown} /></div>
      )}
      {!result && !error && <div className={styles.thinking} aria-live="polite">{text ? 'Checking every number…' : status}</div>}
      {error && <div className={styles.error} role="alert">{error.message}</div>}
      {result && (
        <div className={styles.answer}>
          <MiniMarkdown text={result.answer} className={styles.markdown} />
          <div className={styles.meta}>
            {result.route === 'small_talk' ? null : result.kind === 'general'
              ? <Pill title="Answered from the model's general knowledge (and Signal's research library, if cited), not from your data."><BookOpen size={11} /> General knowledge — not from your data</Pill>
              : result.grounding.verified
              ? <Pill tone="good"><CheckCircle2 size={11} /> Numbers verified{result.grounding.checked ? ` (${result.grounding.checked})` : ''}</Pill>
              : <Pill tone="warn" title={`Not found in the data: ${result.grounding.unsupported.join(', ')}`}><TriangleAlert size={11} /> Some numbers unverified</Pill>}
            <span className={page.muted}>{result.provider} · {result.model} · {(result.latency_ms / 1000).toFixed(1)} s</span>
            {feedback && result.answer_id && <Feedback answerId={result.answer_id} onRetry={onRetry} />}
          </div>
          {result.sources.length > 0 && (
            <details className={styles.sources}>
              <summary><ChevronDown size={13} /> Sources ({result.sources.length} {result.sources.length === 1 ? 'lookup' : 'lookups'})</summary>
              <ul>
                {result.sources.map((source, i) => (
                  <li key={i} className={source.ok ? undefined : styles.failed}>
                    <code>{source.tool}</code> <span className={page.muted}>{Object.entries(source.args).map(([k, v]) => `${k}=${v}`).join(', ')}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}
          {onFollowUp && result.follow_ups?.length > 0 && (
            <div className={styles.followUps} aria-label="Suggested follow-ups">
              {result.follow_ups.map(text => <button key={text} type="button" className={styles.suggestion} onClick={() => onFollowUp(text)}>{text}</button>)}
            </div>
          )}
        </div>
      )}
    </div>
  )
}

const COMMENT_MAX = 500

/** Thumbs up / down on one answer; a thumbs-down can say what was wrong, and then try again with that as a hint.
 * Stored locally in logs/ask_feedback.jsonl; a thumbs up may teach Ask the answer's lookups. */
function Feedback({ answerId, onRetry }) {
  const save = useAskFeedback()
  const [rating, setRating] = useState(null)
  const [comment, setComment] = useState('')
  const [sent, setSent] = useState(null)
  const rate = value => {
    setRating(value)
    setSent(null)
    if (value === 'up') save.mutate({ answerId, rating: 'up' }, { onSuccess: setSent })
  }
  const sendDown = event => {
    event.preventDefault()
    save.mutate({ answerId, rating: 'down', comment: comment.trim() }, { onSuccess: setSent })
  }
  return (
    <span className={styles.feedback}>
      <button type="button" className={styles.thumb} aria-label="Good answer" aria-pressed={rating === 'up'} onClick={() => rate('up')} disabled={save.isPending}>
        <ThumbsUp size={13} />
      </button>
      <button type="button" className={styles.thumb} aria-label="Bad answer" aria-pressed={rating === 'down'} onClick={() => rate('down')} disabled={save.isPending}>
        <ThumbsDown size={13} />
      </button>
      {rating === 'down' && !sent && (
        <form className={styles.comment} onSubmit={sendDown}>
          <input className={inputClass} value={comment} maxLength={COMMENT_MAX} placeholder="What was wrong? (optional)"
            aria-label="What was wrong with this answer" onChange={e => setComment(e.target.value)} />
          <Button type="submit" size="small" disabled={save.isPending}>Send</Button>
        </form>
      )}
      {sent && <span className={page.muted} role="status">{sent.learned ? 'Thanks. Signal will look similar questions up this way.' : 'Thanks for the feedback'}</span>}
      {sent?.retry && onRetry && (
        <Button size="small" icon={RotateCcw} onClick={() => onRetry(comment.trim())}>Try again with this hint</Button>
      )}
      {save.isError && <span className={styles.error} role="alert">{save.error.message}</span>}
    </span>
  )
}
