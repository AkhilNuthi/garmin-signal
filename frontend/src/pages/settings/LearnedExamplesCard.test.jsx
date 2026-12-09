import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../app/providers/ToastProvider.jsx'
import { LearnedExamplesCard } from './LearnedExamplesCard.jsx'

const EXAMPLE = { id: 'e1', signature: 'summarize_metric(metric=steps, window=<window>)', phrasings: ['Steps last week?'], strength: 3,
  source: 'corrected', tools: [{ tool: 'summarize_metric', args: { metric: 'steps', window: '<window>' } }] }

function mockApi({ feedback = true, examples = [EXAMPLE] } = {}) {
  const fetchMock = vi.fn(async (url, init = {}) => {
    const body = url.startsWith('/api/llm/status') ? { feedback }
      : url === '/api/ask/memory' && (init.method ?? 'GET') === 'GET' ? { enabled: true, count: examples.length, examples }
        : url === '/api/preferences' ? { assistant: { memory_enabled: false } } : null
    return body === null ? new Response(null, { status: 204 })
      : new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function renderCard(memoryEnabled = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><ToastProvider>
    <LearnedExamplesCard settings={{ assistant: { memory_enabled: memoryEnabled } }} />
  </ToastProvider></QueryClientProvider>)
}

afterEach(() => vi.unstubAllGlobals())

describe('LearnedExamplesCard', () => {
  it('lists examples and forgets one, or all', async () => {
    const fetchMock = mockApi()
    renderCard()
    expect(await screen.findByText('Learned examples (1)')).toBeTruthy()
    expect(screen.getByText('summarize_metric(metric=steps, window=<window>)')).toBeTruthy()
    expect(screen.getByText('Corrected')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Forget "Steps last week?"' }))
    fireEvent.click(screen.getByRole('button', { name: 'Forget all' }))
    await screen.findByText('All examples forgotten')
    const deletes = fetchMock.mock.calls.filter(([, init]) => init?.method === 'DELETE').map(([url]) => url)
    expect(deletes).toEqual(['/api/ask/memory/e1', '/api/ask/memory'])
  })

  it('switches their use off', async () => {
    const fetchMock = mockApi()
    renderCard()
    fireEvent.click(await screen.findByRole('checkbox', { name: /Use them when answering/ }))
    await screen.findByText('Learned examples off')
    const put = fetchMock.mock.calls.find(([url]) => url === '/api/preferences')
    expect(JSON.parse(put[1].body)).toEqual({ ask_memory_enabled: false })
  })

  it('is hidden where Signal does not collect feedback', async () => {
    mockApi({ feedback: false })
    renderCard()
    await new Promise(r => setTimeout(r, 50))
    expect(screen.queryByText(/Learned examples/)).toBeNull()
  })
})
