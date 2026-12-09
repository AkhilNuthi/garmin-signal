import { describe, expect, it } from 'vitest'
import {
  blockRing, boundsOf, circleRing, etaLabel, gapGeoJSON, linesGeoJSON, maxSquare, periodRange, replayAt, routePeriods, replaySpan, squareGeoJSON, targetsGeoJSON, tileBounds, tilesGeoJSON,
} from './explorerMath.js'

describe('explorerMath', () => {
  it('matches the backend tile grid', () => {
    const [w, s, e, n] = tileBounds(8186, 5448, 14) // contains central London (51.5074, -0.1278)
    expect(w).toBeLessThan(-0.1278)
    expect(e).toBeGreaterThan(-0.1278)
    expect(s).toBeLessThan(51.5074)
    expect(n).toBeGreaterThan(51.5074)
    expect(tileBounds(8192, 8192, 14)[0]).toBeCloseTo(0)
  })

  it('builds blocks from the top-left tile', () => {
    const ring = blockRing(10, 20, 14, 3)
    const [w, , , n] = tileBounds(10, 20, 14)
    const [, s, e] = tileBounds(12, 22, 14)
    expect(ring).toEqual([[w, n], [e, n], [e, s], [w, s], [w, n]])
  })

  it('makes GeoJSON for tiles, square, gap and lines', () => {
    expect(tilesGeoJSON([{ x: 1, y: 2, cluster: true, new: false, visits: 3 }], 14).features[0].properties)
      .toEqual({ cluster: true, fresh: false, visits: 3 })
    expect(squareGeoJSON(null, 14).features).toHaveLength(0)
    expect(squareGeoJSON({ size: 2, x: 1, y: 1 }, 14).features).toHaveLength(1)
    expect(gapGeoJSON({ missing: [[1, 1], [2, 1]] }, 14).features).toHaveLength(2)
    expect(targetsGeoJSON(null, 14).features).toHaveLength(0)
    expect(targetsGeoJSON({ square: [{ x: 1, y: 1 }], nearest: [{ x: 1, y: 1 }, { x: 2, y: 1 }] }, 14).features.map(f => f.properties.kind))
      .toEqual(['square', 'near'])
    expect(linesGeoJSON([{ coords: [[0, 0]] }, { coords: [[0, 0], [1, 1]], sport: 'Run' }]).features).toHaveLength(1)
  })

  it('draws closed circles of the right size and computes bounds', () => {
    const ring = circleRing(8.5, 47.4, 500)
    expect(ring[0]).toEqual(ring.at(-1))
    const [[w, s], [e, n]] = boundsOf(ring)
    expect((n - s) * 111_320).toBeCloseTo(1000, -1)
    expect(e).toBeGreaterThan(w)
    expect(boundsOf([])).toBeNull()
  })

  it('labels ETAs', () => {
    expect(etaLabel(null)).toBeNull()
    expect(etaLabel(1)).toBe('≈ 1 day')
    expect(etaLabel(30)).toBe('≈ 4 weeks')
    expect(etaLabel(300)).toBe('≈ 10 months')
  })

  it('finds the max square like the backend', () => {
    const block = [[0, 0], [1, 0], [0, 1], [1, 1], [2, 1], [5, 5]].map(([x, y]) => ({ x, y }))
    expect(maxSquare(block)).toEqual({ size: 2, x: 0, y: 0 })
    expect(maxSquare([])).toEqual({ size: 0, x: 0, y: 0 })
  })

  it('replays tiles and routes up to a date, counting hidden tiles', () => {
    const tiles = [
      { x: 0, y: 0, first_date: '2026-06-01' }, { x: 1, y: 0, first_date: '2026-06-01' },
      { x: 0, y: 1, first_date: '2026-07-01' }, { x: 1, y: 1, first_date: '2026-08-01' },
    ]
    const lines = [{ date: '2026-06-01', coords: [] }, { date: '2026-08-01', coords: [] }]
    expect(replaySpan(tiles, ['2026-05-20'])).toEqual({ start: '2026-05-20', end: '2026-08-01', days: 73 })
    expect(replaySpan([])).toBeNull()
    const july = replayAt(tiles, ['2026-05-20', '2026-09-01'], lines, '2026-07-10')
    expect(july.tiles).toHaveLength(3)
    expect(july.count).toBe(4)
    expect(july.square).toEqual({ size: 1, x: 0, y: 0 })
    expect(replayAt(tiles, [], lines, '2026-01-01').square).toBeNull()
    expect(july.tiles.filter(t => t.new).map(t => t.first_date)).toEqual(['2026-07-01'])
    expect(july.lines).toHaveLength(1)
    expect(replayAt(tiles, [], lines, '2026-08-01').square).toEqual({ size: 2, x: 0, y: 0 })
  })

  it('turns a year and month into a date range and lists periods with routes', () => {
    expect(periodRange('all', 'all')).toBeNull()
    expect(periodRange('2026', 'all')).toEqual({ since: '2026-01-01', until: '2026-12-31' })
    expect(periodRange('2024', '2')).toEqual({ since: '2024-02-01', until: '2024-02-29' })
    expect(routePeriods([{ date: '2025-03-02' }, { date: '2026-10-04' }, { date: '2026-07-01' }, { date: '2026-10-09' }, {}]))
      .toEqual([{ year: '2026', months: [7, 10] }, { year: '2025', months: [3] }])
  })
})
