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
  sources: [{ tool: 'compare_periods', args: { metric: 'sleep_score' }, ok: true }],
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

function renderPage(status, askReply = () => new Response(sse(STREAM), { status: 200, headers: { 'Content-Type': 'text/event-stream' } })) {
  const fetchMock = vi.fn(async url => {
    if (url.startsWith('/api/settings')) return json({ live_configured: false, data_range: {} })
    if (url.startsWith('/api/llm/status')) return json(status)
    if (url.startsWith('/api/ask/stream')) return askReply()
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
})
