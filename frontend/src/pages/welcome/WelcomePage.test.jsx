import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ModeProvider } from '../../app/providers/ModeProvider.jsx'
import WelcomePage from './WelcomePage.jsx'

const SETTINGS = {
  live_configured: false, key_source: null, sync_daily_at: '06:00', timezone: '', journey_start_date: null,
  locked: { garmin_key: false, sync_daily_at: false, timezone: false }, sync: [], data_range: {},
}

function mockApi(onConnect) {
  vi.stubGlobal('fetch', vi.fn(async (url, init = {}) => {
    const body = url.startsWith('/api/connection') && init.method === 'PUT' ? onConnect(JSON.parse(init.body)) : { status: 200, json: SETTINGS }
    return new Response(JSON.stringify(body.json), { status: body.status, headers: { 'Content-Type': 'application/json' } })
  }))
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <ModeProvider><MemoryRouter><WelcomePage /></MemoryRouter></ModeProvider>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('WelcomePage', () => {
  it('shows Garmin\'s reason when a key is rejected and moves on when accepted', async () => {
    const keys = []
    mockApi(({ api_key }) => {
      keys.push(api_key)
      return api_key === 'good-key-123'
        ? { status: 200, json: { ...SETTINGS, live_configured: true, key_source: 'app' } }
        : { status: 400, json: { detail: 'Garmin rejected the Personal API key (HTTP 401).' } }
    })
    renderPage()
    fireEvent.click(await screen.findByRole('button', { name: /Connect my Garmin/ }))
    const input = screen.getByPlaceholderText('Paste your key')

    fireEvent.change(input, { target: { value: 'bad-key-123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }))
    expect((await screen.findByRole('alert')).textContent).toContain('rejected')

    fireEvent.change(input, { target: { value: '  good-key-123 ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Connect' }))
    expect(await screen.findByText('A few details')).toBeTruthy()
    expect(keys).toEqual(['bad-key-123', 'good-key-123'])
  })
})
