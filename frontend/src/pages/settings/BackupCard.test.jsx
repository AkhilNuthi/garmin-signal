import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../../app/providers/ToastProvider.jsx'
import BackupCard from './BackupCard.jsx'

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
    const fetch = vi.fn(async () => new Response(JSON.stringify({ schema_version: 6, data_range: { first: '2026-01-05', last: '2026-11-01' } }),
      { status: 200, headers: { 'Content-Type': 'application/json' } }))
    vi.stubGlobal('fetch', fetch)
    renderCard()
    const file = chooseFile()

    const dialog = screen.getByRole('alertdialog', { name: /Replace your data with this backup/ })
    expect(dialog.textContent).toContain('safety copy')
    expect(fetch).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Replace my data' }))
    expect(await screen.findByText(/Backup restored: your data from Jan 5, 2026 to Nov 1, 2026/)).toBeTruthy()
    const [url, init] = fetch.mock.calls[0]
    expect(url).toBe('/api/restore')
    expect(init.body).toBe(file)
    expect(init.headers['Content-Type']).toBe('application/octet-stream')
    expect(screen.queryByRole('alertdialog')).toBeNull()
  })

  it('cancelling leaves the data alone and errors are shown', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ detail: 'This file is not a Signal backup.' }), { status: 400 })))
    renderCard()
    chooseFile()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('alertdialog')).toBeNull()
    expect(fetch).not.toHaveBeenCalled()

    chooseFile('holiday-photos.zip')
    fireEvent.click(screen.getByRole('button', { name: 'Replace my data' }))
    expect(await screen.findByText('This file is not a Signal backup.')).toBeTruthy()
  })
})
