import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AiHealthCard } from './AiHealthCard.jsx'

const STATS = { latency_p50_ms: 4800, latency_p95_ms: 12300, verified_rate: 0.96, repair_rate: 0.08, tokens_per_s: 31.2 }
const HEALTH = {
  days: 7, questions: 25, small_talk: 2, ...STATS,
  feedback: { up: 9, down: 1, up_rate: 0.9 },
  memory: { examples: 4, corrected: 1, used_rate: 0.4, with_memory: { up: 4, down: 0, up_rate: 1 }, without_memory: { up: 5, down: 1, up_rate: 0.833 } },
  by_model: [{ provider: 'ollama', model: 'qwen3:8b', questions: 25, ...STATS, up: 9, down: 1, up_rate: 0.9 }],
  by_prompt_version: [{ prompt_version: 'abc123', questions: 25, ...STATS }],
  recent_down: [{ timestamp: '2026-11-17T10:00:00+00:00', answer_id: 'a1', model: 'qwen3:8b', prompt_version: 'abc123', question: 'How far did I run in September?' }],
}

function mockApi(body) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })))
}

function renderCard() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><AiHealthCard /></QueryClientProvider>)
}

afterEach(() => vi.unstubAllGlobals())

describe('AiHealthCard', () => {
  it('shows KPI tiles, the by-model table and recent thumbs down', async () => {
    mockApi(HEALTH)
    renderCard()
    expect(await screen.findByText('4.8 · 12.3')).toBeTruthy()
    expect(screen.getByText('96')).toBeTruthy()
    expect(screen.getByText('9 up · 1 down')).toBeTruthy()
    const row = screen.getByRole('row', { name: /qwen3:8b/ })
    expect(within(row).getByText('25')).toBeTruthy()
    expect(within(row).getByText('9 / 1')).toBeTruthy()
    expect(screen.getByText('How far did I run in September?')).toBeTruthy()
    expect(screen.getByText(/4 stored, used in 40% of answers/)).toBeTruthy()
    expect(fetch).toHaveBeenCalledWith('/api/ai/health?days=7', expect.anything())
  })

  it('says when nothing has been asked and refetches for a wider window', async () => {
    mockApi({ ...HEALTH, questions: 0, by_model: [], recent_down: [] })
    renderCard()
    expect(await screen.findByText(/No questions in the last 7 days/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '30d' }))
    await vi.waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/ai/health?days=30', expect.anything()))
  })
})
