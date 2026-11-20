import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { UpdateBanner } from './UpdateBanner.jsx'

const UPDATE = { current: '0.6.0', latest: '0.7.0', available: true, url: 'https://gitlab.com/x/-/releases/v0.7.0', checked_at: '2026-11-20T10:00:00+00:00', error: null }

/** Seeds the cached /api/updates answer (fresh for an hour, so nothing is fetched). */
function renderBanner(update) {
  vi.stubGlobal('fetch', vi.fn())
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  client.setQueryData(['updates'], update)
  return render(<QueryClientProvider client={client}><UpdateBanner /></QueryClientProvider>)
}

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

describe('UpdateBanner', () => {
  it('explains how to update and stays hidden for that version once dismissed', async () => {
    const first = renderBanner(UPDATE)
    const banner = await screen.findByRole('status')
    expect(banner.textContent).toContain('Signal 0.7.0 is available')
    expect(banner.textContent).toContain('docker compose pull && docker compose up -d')
    expect(screen.getByRole('link', { name: "See what's new" }).getAttribute('href')).toBe(UPDATE.url)

    fireEvent.click(screen.getByRole('button', { name: 'Hide the notice for version 0.7.0' }))
    expect(screen.queryByRole('status')).toBeNull()
    first.unmount()

    renderBanner(UPDATE)
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('comes back for a newer version and stays away when there is nothing new', async () => {
    window.localStorage.setItem('signal.updateDismissed', '0.7.0')
    const first = renderBanner({ ...UPDATE, latest: '0.8.0' })
    expect((await screen.findByRole('status')).textContent).toContain('Signal 0.8.0 is available')
    first.unmount()

    renderBanner({ ...UPDATE, latest: '0.6.0', available: false })
    expect(screen.queryByRole('status')).toBeNull()
    expect(fetch).not.toHaveBeenCalled()
  })
})
