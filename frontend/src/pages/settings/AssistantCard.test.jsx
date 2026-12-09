import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ModeProvider } from '../../app/providers/ModeProvider.jsx'
import { ToastProvider } from '../../app/providers/ToastProvider.jsx'
import { AssistantCard } from './AssistantCard.jsx'

const SETTINGS = { assistant: { provider: 'ollama', models: { ollama: 'qwen3:8b' } } }
const LOADED = { provider: 'ollama', model: 'qwen3:8b', reachable: true, error: null, privacy: 'local', loaded: true, gpu_percent: 100,
  size_bytes: 6_000_000_000, keep_alive: '10m' }

function mockApi() {
  const fetchMock = vi.fn(async (url, init = {}) => {
    const body = url === '/api/llm/unload' && init.method === 'POST' ? { ...LOADED, loaded: false }
      : url.startsWith('/api/llm/status') ? LOADED : {}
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
})
