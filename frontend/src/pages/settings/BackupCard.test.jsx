import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../app/providers/ToastProvider.jsx'
import BackupCard from './BackupCard.jsx'

const SETTINGS = { check_updates: true, locked: { check_updates: false } }
const UPDATES = { current: '0.6.0', latest: '0.7.0', available: true, url: null, error: null }

/** Answers /api/restore with `restore` ([status, body]) and records each upload. */
function mockApi(restore) {
  const uploads = []
  vi.stubGlobal('fetch', vi.fn(async (url, init = {}) => {
    if (url === '/api/restore') uploads.push(init)
    const [status, body] = url === '/api/restore' ? restore : [200, url === '/api/updates' ? UPDATES : SETTINGS]
    return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
  }))
  return uploads
}

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><ToastProvider><BackupCard /></ToastProvider></QueryClientProvider>)
}

function chooseFile(name = 'garmin-signal-backup-2026-11-01.sqlite3') {
  const file = new File(['SQLite format 3'], name)
  fireEvent.change(screen.getByLabelText('Backup file to restore'), { target: { files: [file] } })
  return file
}

afterEach(() => vi.unstubAllGlobals())

describe('BackupCard', () => {
  it('asks before replacing data, then uploads the raw file', async () => {
    const uploads = mockApi([200, { schema_version: 6, data_range: { first: '2026-01-05', last: '2026-11-01' } }])
    renderCard()
    const file = chooseFile()

    const dialog = screen.getByRole('alertdialog', { name: /Replace your data with this backup/ })
    expect(dialog.textContent).toContain('safety copy')
    expect(uploads).toHaveLength(0)

    fireEvent.click(screen.getByRole('button', { name: 'Replace my data' }))
    expect(await screen.findByText(/Backup restored: your data from Jan 5, 2026 to Nov 1, 2026/)).toBeTruthy()
    const [init] = uploads
    expect(init.method).toBe('POST')
    expect(init.body).toBe(file)
    expect(init.headers['Content-Type']).toBe('application/octet-stream')
    expect(screen.queryByRole('alertdialog')).toBeNull()
  })

  it('cancelling leaves the data alone and errors are shown', async () => {
    const uploads = mockApi([400, { detail: 'This file is not a Signal backup.' }])
    renderCard()
    chooseFile()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('alertdialog')).toBeNull()
    expect(uploads).toHaveLength(0)

    chooseFile('holiday-photos.zip')
    fireEvent.click(screen.getByRole('button', { name: 'Replace my data' }))
    expect(await screen.findByText('This file is not a Signal backup.')).toBeTruthy()
  })

  it('shows the update status and lets you turn the check off', async () => {
    mockApi([200, {}])
    renderCard()
    expect(await screen.findByText('Signal 0.7.0 is available — you have 0.6.0.')).toBeTruthy()
    const toggle = screen.getByRole('checkbox', { name: 'Check for new versions of Signal' })
    expect(toggle.checked).toBe(true)
    fireEvent.click(toggle)
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/preferences', expect.objectContaining({ method: 'PUT', body: '{"check_updates":false}' })))
  })
})
