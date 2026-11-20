import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { request } from '../api/client.js'
import { AuthGate } from './AuthGate.jsx'

const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

/** A tiny backend: the password is "open sesame"; logins are rate-limited after `limitAfter` wrong tries. */
function mockApi({ signedIn = false, limitAfter = Infinity } = {}) {
  let session = signedIn
  let failures = 0
  const calls = []
  vi.stubGlobal('fetch', vi.fn(async (url, init = {}) => {
    calls.push(url)
    if (url === '/api/auth/status') return json(200, { enabled: true, authenticated: session })
    if (url === '/api/auth/login') {
      if (failures >= limitAfter) return json(429, { detail: 'Too many wrong attempts. Try again in 30 seconds.' })
      if (JSON.parse(init.body).password !== 'open sesame') {
        failures += 1
        return json(401, { detail: "That password isn't right." })
      }
      session = true
      return json(200, { enabled: true, authenticated: true })
    }
    return session ? json(200, { name: 'Dashboard data' }) : json(401, { detail: 'Sign in to continue.' })
  }))
  return { calls, expire: () => { session = false } }
}

function Dashboard() {
  const data = useQuery({ queryKey: ['data'], queryFn: () => request('/api/today') })
  return <p>{data.data?.name ?? 'loading'}</p>
}

function renderGate() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><AuthGate><Dashboard /></AuthGate></QueryClientProvider>)
}

const signIn = password => {
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: password } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
}

afterEach(() => vi.unstubAllGlobals())

describe('AuthGate', () => {
  it('shows the lock screen without loading data, then signs in and refetches', async () => {
    const api = mockApi()
    renderGate()
    expect(await screen.findByText('Signal is locked')).toBeTruthy()
    expect(api.calls).not.toContain('/api/today')

    signIn('wrong guess')
    expect((await screen.findByRole('alert')).textContent).toContain("isn't right")

    signIn('open sesame')
    expect(await screen.findByText('Dashboard data')).toBeTruthy()
    expect(screen.queryByText('Signal is locked')).toBeNull()
  })

  it('explains the pause when sign-in is rate limited', async () => {
    mockApi({ limitAfter: 0 })
    renderGate()
    await screen.findByText('Signal is locked')
    signIn('open sesame')
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Try again in 30 seconds')
    expect(alert.textContent).toContain('protects your data')
  })

  it('locks again when a request comes back 401', async () => {
    const api = mockApi({ signedIn: true })
    renderGate()
    expect(await screen.findByText('Dashboard data')).toBeTruthy()
    api.expire()
    await expect(request('/api/settings')).rejects.toThrow('Sign in to continue.')
    expect(await screen.findByText('Signal is locked')).toBeTruthy()
  })
})
