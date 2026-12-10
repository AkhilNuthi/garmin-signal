import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ModeProvider } from '../../app/providers/ModeProvider.jsx'
import { ToastProvider } from '../../app/providers/ToastProvider.jsx'
import { AssistantCard } from './AssistantCard.jsx'

const SETTINGS = { assistant: { provider: 'ollama', models: { ollama: 'qwen3:8b' } } }
const PRESETS = [{ key: 'compact', model: 'signal-ask:0.1', label: 'Compact (recommended)', note: 'About 300 MB.' },
  { key: 'large', model: 'qwen3:8b', label: 'Large', note: 'About 6 GB.' }]
const LOADED = { provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local', loaded: true, gpu_percent: 100,
  size_bytes: 6_000_000_000, keep_alive: '10m', presets: PRESETS }

function mockApi(status = LOADED) {
  const fetchMock = vi.fn(async (url, init = {}) => {
    if (url === '/api/llm/pull') {
      const events = [{ type: 'progress', status: 'downloading', completed: 150, total: 300 }, { type: 'done', model: 'signal-ask:0.1' }]
      return new Response(events.map(e => `data: ${JSON.stringify(e)}\n\n`).join(''), { status: 200, headers: { 'Content-Type': 'text/event-stream' } })
    }
    const body = url === '/api/llm/unload' && init.method === 'POST' ? { ...LOADED, loaded: false }
      : url.startsWith('/api/llm/status') ? status : {}
    return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

describe('AssistantCard', () => {
  it('frees the local model on request', async () => {
    const fetchMock = mockApi()
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={client}><MemoryRouter><ModeProvider><ToastProvider>
      <AssistantCard settings={SETTINGS} />
    </ToastProvider></ModeProvider></MemoryRouter></QueryClientProvider>)
    expect(await screen.findByText(/qwen3:8b is loaded \(6\.0 GB\)/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Free GPU memory now' }))
    expect(await screen.findByText(/GPU memory freed/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Free GPU memory now' })).toBeNull()
    expect(fetchMock.mock.calls.some(([url, init]) => url === '/api/llm/unload' && init.method === 'POST')).toBe(true)
  })

  it('switches to the compact preset and downloads it', async () => {
    const fetchMock = mockApi()
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={client}><MemoryRouter><ModeProvider><ToastProvider>
      <AssistantCard settings={SETTINGS} />
    </ToastProvider></ModeProvider></MemoryRouter></QueryClientProvider>)
    fireEvent.click(await screen.findByRole('button', { name: 'Compact (recommended)' }))
    expect(screen.getByText('signal-ask:0.1')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Download' }))
    expect(await screen.findByText('signal-ask:0.1 downloaded')).toBeTruthy()
    const pull = fetchMock.mock.calls.find(([url]) => url === '/api/llm/pull')
    expect(JSON.parse(pull[1].body)).toEqual({ model: 'signal-ask:0.1' })
    fireEvent.click(screen.getByRole('button', { name: 'Use this model' }))
    const put = await vi.waitFor(() => fetchMock.mock.calls.find(([url, init]) => url === '/api/preferences' && init.method === 'PUT') ?? Promise.reject())
    expect(JSON.parse(put[1].body)).toEqual({ ollama_model: 'signal-ask:0.1' })
  })

  it('says how to build a preset that is not published yet instead of offering a download', async () => {
    const unpublished = [{ ...PRESETS[0], pullable: false, hint: 'Build it with the garmin-signal-ml repo.' }, PRESETS[1]]
    mockApi({ ...LOADED, presets: unpublished })
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(<QueryClientProvider client={client}><MemoryRouter><ModeProvider><ToastProvider>
      <AssistantCard settings={SETTINGS} />
    </ToastProvider></ModeProvider></MemoryRouter></QueryClientProvider>)
    fireEvent.click(await screen.findByRole('button', { name: 'Compact (recommended)' }))
    expect(screen.getByText(/Build it with the garmin-signal-ml repo/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Download' })).toBeNull()
  })
})
