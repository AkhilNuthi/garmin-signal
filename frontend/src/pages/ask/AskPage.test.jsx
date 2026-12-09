import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ModeProvider } from '../../app/providers/ModeProvider.jsx'
import { MiniMarkdown } from '../../components/MiniMarkdown.jsx'
import AskPage from './AskPage.jsx'

const json = body => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })

const ANSWER = {
  answer: 'Your sleep score averaged **70.0** last week, down 9.2% from 77.1.',
  answer_id: 'a'.repeat(32),
  kind: 'data',
  follow_ups: ['And the week before?', 'How has my sleep score changed over the last 90 days?'],
  sources: [{ tool: 'compare_periods', args: { metric: 'sleep_score', window: 'last_week', extra: ['x'] }, ok: true }],
  grounding: { checked: 3, unsupported: [], verified: true },
  provider: 'ollama', model: 'qwen3:8b', privacy: 'local', rounds: 1, usage: {}, latency_ms: 2400,
}

const sse = events => events.map(e => `data: ${JSON.stringify(e)}

`).join('')
const STREAM = [
  { type: 'tool', tool: 'compare_periods', args: { metric: 'sleep_score' } },
  { type: 'text', delta: 'Your sleep score ' }, { type: 'text', delta: 'averaged 70.0…' },
  { type: 'done', result: ANSWER },
]

function renderPage(status, askReply = () => new Response(sse(STREAM), { status: 200, headers: { 'Content-Type': 'text/event-stream' } }), feedbackReply = {}) {
  const fetchMock = vi.fn(async url => {
    if (url.startsWith('/api/settings')) return json({ live_configured: false, data_range: {} })
    if (url.startsWith('/api/llm/status')) return json(status)
    if (url.startsWith('/api/ask/stream')) return askReply()
    if (url.startsWith('/api/ask/feedback')) return json(feedbackReply)
    return json({})
  })
  vi.stubGlobal('fetch', fetchMock)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter><ModeProvider><AskPage /></ModeProvider></MemoryRouter>
    </QueryClientProvider>,
  )
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

describe('AskPage', () => {
  it('asks a suggested question and shows a verified answer with its sources', async () => {
    const fetchMock = renderPage({ provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local' })
    expect(await screen.findByText('Local · qwen3:8b')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /How did I sleep last week/ }))
    expect(await screen.findByText(/Numbers verified/)).toBeTruthy()
    expect(screen.getByText('70.0').tagName).toBe('STRONG')
    expect(screen.getByText(/Sources \(1 lookup\)/)).toBeTruthy()
    const askCall = fetchMock.mock.calls.find(([url]) => url.startsWith('/api/ask/stream'))
    expect(askCall[0]).toContain('mode=demo')
  })

  it('shows the answer while it is still being written', async () => {
    let controller
    const body = new ReadableStream({ start(c) { controller = c } })
    renderPage({ provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local' },
      () => new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } }))
    await screen.findByText('Local · qwen3:8b')
    fireEvent.click(screen.getByRole('button', { name: /How did I sleep last week/ }))
    const encode = events => controller.enqueue(new TextEncoder().encode(sse(events)))
    encode(STREAM.slice(0, 1))
    expect(await screen.findByText('Looking up compare periods…')).toBeTruthy()
    encode(STREAM.slice(1, 2))
    expect(await screen.findByText(/Your sleep score/)).toBeTruthy()
    expect(screen.getByText('Checking every number…')).toBeTruthy()
    expect(screen.queryByText(/Numbers verified/)).toBeNull()
    encode(STREAM.slice(3))
    controller.close()
    expect(await screen.findByText(/Numbers verified/)).toBeTruthy()
  })

  it('keeps the first draft visible while its numbers are re-checked', async () => {
    let controller
    const body = new ReadableStream({ start(c) { controller = c } })
    renderPage({ provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local' },
      () => new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } }))
    await screen.findByText('Local · qwen3:8b')
    fireEvent.click(screen.getByRole('button', { name: /How did I sleep last week/ }))
    const encode = events => controller.enqueue(new TextEncoder().encode(sse(events)))
    encode([{ type: 'text', delta: 'Body Battery is an energy estimate.' }, { type: 'reset', reason: 'checking' }])
    expect(await screen.findByText('Double-checking the numbers…')).toBeTruthy()
    expect(screen.getByText('Body Battery is an energy estimate.')).toBeTruthy()
    encode([{ type: 'text', delta: 'Corrected answer.' }])
    expect(await screen.findByText('Corrected answer.')).toBeTruthy()
    expect(screen.queryByText('Body Battery is an energy estimate.')).toBeNull()
    controller.close()
  })

  it('shows an error sent after the stream started', async () => {
    renderPage({ provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local' },
      () => new Response(sse([{ type: 'error', detail: 'Ollama stopped.' }]), { status: 200 }))
    await screen.findByText('Local · qwen3:8b')
    fireEvent.click(screen.getByRole('button', { name: /How did I sleep last week/ }))
    expect((await screen.findByRole('alert')).textContent).toBe('Ollama stopped.')
  })

  it('offers follow-ups that carry the earlier lookups', async () => {
    const fetchMock = renderPage({ provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local' },
      () => new Response(sse(STREAM), { status: 200, headers: { 'Content-Type': 'text/event-stream' } }))
    fireEvent.click(await screen.findByRole('button', { name: /How did I sleep last week/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'And the week before?' }))
    await screen.findByText('And the week before?', { selector: 'div' })
    const calls = fetchMock.mock.calls.filter(([url]) => url.startsWith('/api/ask/stream'))
    expect(calls).toHaveLength(2)
    const { question, history } = JSON.parse(calls[1][1].body)
    expect(question).toBe('And the week before?')
    expect(history[0]).toEqual({ role: 'user', text: 'How did I sleep last week compared with the week before?' })
    expect(history[1].sources).toEqual([{ tool: 'compare_periods', args: { metric: 'sleep_score', window: 'last_week' } }])
  })

  it('labels a general-knowledge answer instead of checking it against the data', async () => {
    const general = { ...ANSWER, answer: 'HRV is the variation between heartbeats.', kind: 'general', sources: [], follow_ups: [],
      grounding: { checked: 0, unsupported: [], verified: true, general: true } }
    renderPage({ provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local' },
      () => new Response(sse([{ type: 'done', result: general }]), { status: 200 }))
    fireEvent.click(await screen.findByRole('button', { name: /How did I sleep last week/ }))
    expect(await screen.findByText(/General knowledge — not from your data/)).toBeTruthy()
    expect(screen.queryByText(/Numbers verified/)).toBeNull()
  })

  it('sends a thumbs up, and a thumbs down with a comment', async () => {
    const fetchMock = renderPage({ provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local', feedback: true })
    fireEvent.click(await screen.findByRole('button', { name: /How did I sleep last week/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Good answer' }))
    expect(await screen.findByText('Thanks for the feedback')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Bad answer' }))
    fireEvent.change(screen.getByLabelText('What was wrong with this answer'), { target: { value: 'Wrong week' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByText('Thanks for the feedback')).toBeTruthy()
    const sent = fetchMock.mock.calls.filter(([url]) => url.startsWith('/api/ask/feedback')).map(([, init]) => JSON.parse(init.body))
    expect(sent).toEqual([{ answer_id: 'a'.repeat(32), rating: 'up' }, { answer_id: 'a'.repeat(32), rating: 'down', comment: 'Wrong week' }])
  })

  it('tries a wrong answer again with the comment as a hint', async () => {
    const status = { provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local', feedback: true }
    const fetchMock = renderPage(status, undefined, { saved: true, retry: true, learned: false })
    fireEvent.click(await screen.findByRole('button', { name: /How did I sleep last week/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Bad answer' }))
    fireEvent.change(screen.getByLabelText('What was wrong with this answer'), { target: { value: 'I meant September' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Try again with this hint' }))
    expect(await screen.findByText(/Trying again with your hint: “I meant September”/)).toBeTruthy()
    const asks = fetchMock.mock.calls.filter(([url]) => url.startsWith('/api/ask/stream')).map(([, init]) => JSON.parse(init.body))
    expect(asks[1]).toEqual({ question: 'How did I sleep last week compared with the week before?', history: [], hint: 'I meant September', retry_of: 'a'.repeat(32) })
  })

  it('says when a thumbs up taught Signal the lookups', async () => {
    renderPage({ provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local', feedback: true }, undefined, { saved: true, learned: true })
    fireEvent.click(await screen.findByRole('button', { name: /How did I sleep last week/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Good answer' }))
    expect(await screen.findByText(/Signal will look similar questions up this way/)).toBeTruthy()
  })

  it('hides feedback where the server does not collect it', async () => {
    renderPage({ provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local', feedback: false })
    await screen.findByText('Local · qwen3:8b')
    fireEvent.click(screen.getByRole('button', { name: /How did I sleep last week/ }))
    expect(await screen.findByText(/Numbers verified/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Good answer' })).toBeNull()
  })

  it('shows how much memory the local model holds, linking to its settings', async () => {
    renderPage({ provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local', loaded: true, size_bytes: 6_040_000_000 })
    const pill = await screen.findByText('Local · qwen3:8b · 6.0 GB loaded')
    expect(pill.closest('a').getAttribute('href')).toBe('/settings#assistant')
  })

  it('says when Ask is off', async () => {
    renderPage({ provider: 'off', model: null, reachable: false, error: 'AI features are switched off.', privacy: null })
    expect((await screen.findByText('Ask is off')).closest('a').getAttribute('href')).toBe('/settings#assistant')
  })

  it('warns when answers are sent to Anthropic', async () => {
    renderPage({ provider: 'anthropic', model: 'claude-opus-5-5', reachable: true, error: null, privacy: 'sent_to_anthropic' })
    expect(await screen.findByText(/sent to Anthropic/)).toBeTruthy()
  })

  it('points to settings when the model needs setup', async () => {
    renderPage({ provider: 'ollama', model: 'qwen3:8b', reachable: false, error: 'Ollama isn\'t reachable.', privacy: 'local' })
    expect(await screen.findByText(/Ollama isn't reachable/)).toBeTruthy()
    expect(screen.getByRole('link', { name: 'Open settings' }).getAttribute('href')).toBe('/settings#assistant')
  })
})

describe('MiniMarkdown', () => {
  it('renders headings, bullets and bold as elements, never raw HTML', () => {
    const { container } = render(<MiniMarkdown text={'### Watch\n- HRV **low**\n- <b>x</b>\n\nDone.'} />)
    expect(container.querySelector('h4').textContent).toBe('Watch')
    expect(container.querySelectorAll('li')).toHaveLength(2)
    expect(container.querySelector('strong').textContent).toBe('low')
    expect(container.querySelector('b')).toBeNull()
    expect(container.querySelector('p').textContent).toBe('Done.')
  })

  it('renders italics, code, numbered lists and only http(s) links', () => {
    const text = '1. *easy* run\n2. `zone 2`\n\nSee [docs](https://example.com) or [bad](javascript:alert(1)).'
    const { container } = render(<MiniMarkdown text={text} />)
    expect(container.querySelectorAll('ol li')).toHaveLength(2)
    expect(container.querySelector('em').textContent).toBe('easy')
    expect(container.querySelector('code').textContent).toBe('zone 2')
    const links = container.querySelectorAll('a')
    expect(links).toHaveLength(1)
    expect(links[0].getAttribute('href')).toBe('https://example.com')
    expect(links[0].getAttribute('rel')).toBe('noopener noreferrer')
    expect(container.textContent).toContain('[bad](javascript:alert(1))')
  })

  it('leaves underscores in metric names alone', () => {
    const { container } = render(<MiniMarkdown text="Use pace_per_km and run_km." />)
    expect(container.querySelector('em')).toBeNull()
  })
})
