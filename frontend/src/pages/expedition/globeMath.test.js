import { describe, expect, it } from 'vitest'
import { geoArea } from 'd3-geo'
import { antipode, destination, isVisible, lonDelta, rewindForD3, rotationFor, stationFill, routeCoordinates, subsolarPoint, walkerAt } from './globeMath.js'

const BENGALURU = [77.59, 12.98]

describe('globe geometry', () => {
  it('travels a quarter of the equator east from 0°,0° to 90°E', () => {
    const [lon, lat] = destination([0, 0], 90, Math.PI / 2)
    expect(lon).toBeCloseTo(90, 9)
    expect(lat).toBeCloseTo(0, 9)
  })

  it('returns home after a full lap and mirrors the start latitude halfway', () => {
    const [lon, lat] = walkerAt(BENGALURU, 1)
    expect(lon).toBeCloseTo(BENGALURU[0], 6)
    expect(lat).toBeCloseTo(BENGALURU[1], 6)
    expect(walkerAt(BENGALURU, 0.5)[1]).toBeCloseTo(-BENGALURU[1], 6)
  })

  it('samples the route at about one point per degree and ends at the walker', () => {
    const route = routeCoordinates(BENGALURU, 0.25)
    expect(route).toHaveLength(91)
    expect(route.at(-1)[0]).toBeCloseTo(walkerAt(BENGALURU, 0.25)[0], 9)
  })

  it('keeps the walker in view at 70% when the globe rests on it, while home is behind', () => {
    const walker = walkerAt(BENGALURU, 0.7)
    const rotation = rotationFor(walker)
    expect(isVisible(walker, rotation)).toBe(true)
    expect(isVisible(walkerAt(BENGALURU, 0.2), rotation)).toBe(false)
  })

  it('animates longitude the short way round', () => {
    expect(lonDelta(170, -170)).toBe(20)
    expect(lonDelta(-170, 170)).toBe(-20)
  })

  it('puts the sun over the tropic of Cancer at the June solstice, noon UTC on the prime meridian', () => {
    const [lon, lat] = subsolarPoint(new Date(Date.UTC(2026, 5, 21, 12)))
    expect(lat).toBeCloseTo(23.44, 0)
    expect(lon).toBeCloseTo(0, 6)
    expect(antipode([lon, lat])).toEqual([-180, -lat])
  })

  it('rewinds counter-clockwise GeoJSON so a small city stays small on the sphere', () => {
    const ccw = { type: 'Polygon', coordinates: [[[77, 12], [78, 12], [78, 13], [77, 13], [77, 12]]] }
    expect(geoArea(ccw)).toBeGreaterThan(2 * Math.PI)
    const fixed = rewindForD3(ccw)
    expect(geoArea(fixed)).toBeLessThan(0.001)
    expect(rewindForD3(fixed).coordinates).toEqual(fixed.coordinates)
  })

  it('fills evenly spaced stations linearly within each segment', () => {
    const stops = [150, 4_500, 20_000, 40_000]
    expect(stationFill(0, stops)).toBe(0)
    expect(stationFill(75, stops)).toBeCloseTo(12.5, 6)
    expect(stationFill(150, stops)).toBeCloseTo(25, 6)
    expect(stationFill(4_500 + (20_000 - 4_500) / 2, stops)).toBeCloseTo(62.5, 6)
    expect(stationFill(99_999, stops)).toBe(100)
  })
})
