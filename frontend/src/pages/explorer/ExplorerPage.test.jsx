import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ModeProvider } from '../../app/providers/ModeProvider.jsx'
import { ToastProvider } from '../../app/providers/ToastProvider.jsx'
import { RouteSketch } from '../../components/activity/RouteSketch.jsx'
import { writePref } from '../../lib/storage.js'
import { useNewGroundToast } from '../today/useNewGroundToast.js'
import ExplorerPage from './ExplorerPage.jsx'

vi.mock('./ExplorerMap.jsx', () => ({
  default: props => <div data-testid="map" data-tiles={props.tiles?.tiles?.length ?? 0} data-fly={props.flyTo ? `${props.flyTo.x},${props.flyTo.y}` : ''} />,
}))

const json = body => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })

const SUMMARY = {
  zoom: 14, tile_km: 1.66,
  totals: { tiles: 44, max_square: 6, cluster: 23, gps_activities: 119, new_7d: 1, new_30d: 6 },
  next_milestone: { target: 100, remaining: 56, eta_days: 40, pace_per_week: 1.1 },
  square_gap: { size: 7, missing: 7 },
  weekly: [{ week_start: '2026-11-10', new_tiles: 4 }, { week_start: '2026-11-17', new_tiles: 1 }],
  recent: [{ activity_id: 'a1', start_date: '2026-11-16', new_tiles: 3, total_after: 44, sport: 'Run', name: 'Morning run' }],
  methodology: { id: 'explorer', grade: 'B', grade_label: 'Published method, adapted', summary: 's', refs: ['r'], version: '1.0', doc: 'd' },
}

const TARGETS = { origin: 'cluster', square: [{ x: 9, y: 9, km: 3.2, direction: 'NE' }], nearest: [{ x: 4, y: 2, km: 1.4, direction: 'W' }, { x: 9, y: 9, km: 3.2, direction: 'NE' }] }
const PERIOD = { since: '2026-10-01', until: '2026-10-31', tiles: 12, max_square: 2, cluster: 1, gps_activities: 9, new_tiles: 4 }
const RECORDS = [
  { id: 'fastest_pace', title: 'Fastest pace (5 km+)', value: 255, unit: 'sec/km', date: '2026-10-04', activity_id: 'a7', sport: 'Run', name: 'Run' },
  { id: 'longest_walk', title: 'Longest walk', value: 4.12, unit: 'km', date: '2026-10-01', activity_id: 'a8', sport: 'Walk', name: 'Walk' },
]
const TILES = [{ x: 1, y: 2, first_date: '2026-11-16', visits: 1, cluster: false, new: true }]

function wrap(ui, initial = '/explorer') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initial]}><ModeProvider><ToastProvider>{ui}</ToastProvider></ModeProvider></MemoryRouter>
    </QueryClientProvider>,
  )
}

function stubApi(summary = SUMMARY, zones = [], tiles = TILES) {
  vi.stubGlobal('fetch', vi.fn(async url => {
    if (url.startsWith('/api/explorer/tiles') && url.includes('since=')) {
      return json({ zoom: 14, tiles: tiles.slice(0, 1), hidden: 0, hidden_dates: [], max_square: null, gap: null, targets: null, period: PERIOD })
    }
    if (url.startsWith('/api/explorer/records')) return json(url.includes('since=') ? [] : RECORDS)
    if (url.startsWith('/api/activities/a7/track')) return json({ activity_id: 'a7', sport: 'Run', date: '2026-10-04', lines: [[[8.5, 47.4], [8.6, 47.4]]], new_tiles: 0 })
    if (url.startsWith('/api/explorer/tiles')) return json({ zoom: 14, tiles, hidden: zones.length ? 2 : 0, hidden_dates: zones.length ? ['2026-11-01', '2026-11-01'] : [], max_square: null, gap: { size: 7, x: 0, y: 0, missing: [[9, 9]] }, targets: TARGETS })
    if (url.startsWith('/api/explorer/heatmap')) return json({ count: 1, lines: [{ activity_id: 'a1', sport: 'Run', date: '2026-10-04', coords: [[8.5, 47.4], [8.6, 47.4]] }] })
    if (url.startsWith('/api/explorer/privacy-zones')) return json(zones)
    if (url.startsWith('/api/explorer')) return json(summary)
    return json({})
  }))
}

afterEach(() => {
  vi.unstubAllGlobals()
  window.localStorage.clear()
})

describe('ExplorerPage', () => {
  it('shows totals, the map, weekly bars and new ground', async () => {
    stubApi()
    wrap(<ExplorerPage />)
    expect(await screen.findByText('6×6')).toBeTruthy()
    expect(screen.getByText('7 tiles to a 7×7')).toBeTruthy()
    expect(screen.getByText('Morning run')).toBeTruthy()
    expect(screen.getByText(/≈ 6 weeks at your 8-week pace/)).toBeTruthy()
    expect((await screen.findByTestId('map')).dataset.tiles).toBe('1')
  })

  it('explains privacy zones and says how many tiles they hide', async () => {
    stubApi(SUMMARY, [{ zone_id: 1, lat: 47.4, lon: 8.5, radius_m: 500, label: 'Home' }])
    writePref('signal.mode', 'live')
    wrap(<ExplorerPage />)
    expect(await screen.findByText(/2 tiles are hidden by privacy zones/)).toBeTruthy()
    expect(screen.getByText(/tiles it touches are hidden \(they still count\)/)).toBeTruthy()
    expect(screen.getByText('Home · 500 m')).toBeTruthy()
  })

  it('replays tiles unlocking by first-visit date', async () => {
    stubApi(SUMMARY, [], [
      { x: 1, y: 2, first_date: '2026-10-01', visits: 3, cluster: false, new: false },
      { x: 2, y: 2, first_date: '2026-10-01', visits: 1, cluster: false, new: false },
      { x: 3, y: 2, first_date: '2026-11-16', visits: 1, cluster: false, new: true },
    ])
    wrap(<ExplorerPage />)
    const scrubber = await screen.findByRole('slider', { name: 'Replay date' })
    expect(scrubber.getAttribute('aria-valuetext')).toBe('Nov 16, 2026')
    fireEvent.change(scrubber, { target: { value: '0' } })
    expect(screen.getByTestId('map').dataset.tiles).toBe('2')
    expect(screen.getByRole('group', { name: 'Unlock replay' }).textContent).toMatch(/Oct 1, 2026.*2 tiles/)
    fireEvent.click(screen.getByRole('button', { name: 'Replay unlocks' }))
    expect(screen.getByRole('button', { name: 'Pause' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Pause' }))
    fireEvent.click(screen.getByRole('button', { name: 'Exit replay' }))
    expect(screen.getByTestId('map').dataset.tiles).toBe('3')
  })

  it('lists next-square and nearest targets and shows one on the map', async () => {
    stubApi()
    wrap(<ExplorerPage />)
    expect(await screen.findByText('1 tile to a 7×7 square')).toBeTruthy()
    expect(screen.getByText(/from the middle of your cluster/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Show tile 1.4 km W on the map' }))
    expect((await screen.findByTestId('map')).dataset.fly).toBe('4,2')
  })

  it('lists records with routes and draws one on the map', async () => {
    stubApi()
    wrap(<ExplorerPage />)
    expect(await screen.findByText('4:15 /km')).toBeTruthy()
    expect(screen.getByText('4.12 km')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Fastest pace/ }))
    expect(await screen.findByText('Run · Oct 4')).toBeTruthy()
    expect(screen.getByRole('button', { name: /Fastest pace/ }).getAttribute('aria-pressed')).toBe('true')
  })

  it('narrows numbers, tiles and records to a year and month', async () => {
    stubApi()
    wrap(<ExplorerPage />)
    const year = await screen.findByRole('combobox', { name: 'Year' })
    expect(screen.getByRole('combobox', { name: 'Month' }).disabled).toBe(true)
    fireEvent.change(year, { target: { value: '2026' } })
    fireEvent.change(screen.getByRole('combobox', { name: 'Month' }), { target: { value: '10' } })
    expect(await screen.findByText('4 of them for the first time')).toBeTruthy()
    expect(screen.getByText('Activities with GPS')).toBeTruthy()
    expect(await screen.findByText('No records with a GPS route in this period.')).toBeTruthy()
    expect(fetch.mock.calls.some(([url]) => url.includes('/api/explorer/heatmap') && url.includes('since=2026-10-01') && url.includes('until=2026-10-31'))).toBe(true)
  })

  it('explains an empty explorer', async () => {
    stubApi({ ...SUMMARY, totals: { ...SUMMARY.totals, tiles: 0 } })
    wrap(<ExplorerPage />)
    expect(await screen.findByText('No GPS routes yet')).toBeTruthy()
  })
})

describe('RouteSketch', () => {
  it('draws a path for a route and nothing for an empty one', () => {
    const { container, rerender } = render(<RouteSketch lines={[[[8.5, 47.4], [8.51, 47.41], [8.52, 47.4]]]} />)
    expect(container.querySelector('path').getAttribute('d')).toMatch(/^M/)
    rerender(<RouteSketch lines={[[[8.5, 47.4]]]} />)
    expect(container.querySelector('svg')).toBeNull()
  })
})

describe('new-ground toast on Today', () => {
  function Probe({ latest }) {
    useNewGroundToast(latest)
    return null
  }

  it('fires once per activity', async () => {
    const latest = { activity_id: 'a1', new_tiles: 7, name: 'Morning run' }
    const first = wrap(<Probe latest={latest} />, '/today')
    expect(await screen.findByText(/\+7 new tiles on Morning run/)).toBeTruthy()
    first.unmount()
    wrap(<Probe latest={latest} />, '/today')
    expect(screen.queryByText(/\+7 new tiles/)).toBeNull()
  })
})
