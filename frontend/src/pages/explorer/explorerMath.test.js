import { describe, expect, it } from 'vitest'
import { blockRing, boundsOf, circleRing, etaLabel, gapGeoJSON, linesGeoJSON, squareGeoJSON, tileBounds, tilesGeoJSON } from './explorerMath.js'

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
})
