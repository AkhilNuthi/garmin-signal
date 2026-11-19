// Pure spherical geometry for the Expedition globe. Coordinates are [lon, lat] in degrees (GeoJSON order).
import { geoArea, geoDistance } from 'd3-geo'

const RAD = Math.PI / 180
export const ROUTE_BEARING = 90 // the walk leaves home heading due east along a great circle

/** Point reached after travelling `angle` radians of arc from `start` at an initial bearing (degrees). */
export function destination([lon, lat], bearing, angle) {
  const p1 = lat * RAD
  const l1 = lon * RAD
  const b = bearing * RAD
  const p2 = Math.asin(Math.sin(p1) * Math.cos(angle) + Math.cos(p1) * Math.sin(angle) * Math.cos(b))
  const l2 = l1 + Math.atan2(Math.sin(b) * Math.sin(angle) * Math.cos(p1), Math.cos(angle) - Math.sin(p1) * Math.sin(p2))
  return [((l2 / RAD + 540) % 360) - 180, p2 / RAD]
}

/** The walker after `fraction` of a lap (0–1) around the great circle from home. */
export function walkerAt(home, fraction) {
  return destination(home, ROUTE_BEARING, fraction * 2 * Math.PI)
}

/** Points along the route from home up to `fraction` of a lap, about one per degree of arc. */
export function routeCoordinates(home, fraction) {
  const f = Math.max(0, Math.min(1, fraction))
  const steps = Math.max(2, Math.ceil(f * 360))
  return Array.from({ length: steps + 1 }, (_, i) => walkerAt(home, (f * i) / steps))
}

/** Rotation for d3's orthographic projection that puts a point at the centre of the disc. */
export function rotationFor([lon, lat]) {
  return [-lon, -lat, 0]
}

/** True when the point is on the visible hemisphere for a given rotation. */
export function isVisible(point, rotation) {
  return geoDistance(point, [-rotation[0], -rotation[1]]) < Math.PI / 2
}

/** Shortest signed longitude difference, so animations never spin the long way round. */
export function lonDelta(from, to) {
  return ((to - from + 540) % 360) - 180
}

/**
 * Approximate subsolar point for a date: declination from the day of year, longitude from UTC time
 * (ignoring the equation of time, so it can be up to about 4° off). Used only to shade the night side.
 */
export function subsolarPoint(date) {
  const start = Date.UTC(date.getUTCFullYear(), 0, 0)
  const dayOfYear = (date.getTime() - start) / 86_400_000
  const declination = -23.44 * Math.cos(((2 * Math.PI) / 365) * (dayOfYear + 10))
  const hours = date.getUTCHours() + date.getUTCMinutes() / 60
  return [((-15 * (hours - 12) + 540) % 360) - 180, declination]
}

export function antipode([lon, lat]) {
  return [((lon + 360) % 360) - 180, -lat]
}

export const easeInOut = t => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)

/**
 * GeoJSON (RFC 7946, e.g. from OpenStreetMap) winds exterior rings counter-clockwise, but d3's spherical
 * geometry reads that as "everything except this area". Reverse any polygon covering more than a hemisphere.
 */
export function rewindForD3(geometry) {
  if (!geometry) return null
  const polygons = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.type === 'MultiPolygon' ? geometry.coordinates : []
  const fixed = polygons.map(rings => (geoArea({ type: 'Polygon', coordinates: rings }) > 2 * Math.PI ? rings.map(r => [...r].reverse()) : rings))
  return { type: 'MultiPolygon', coordinates: fixed }
}

/**
 * Stations sit evenly along the track (a 153 km city and a 40,075 km Earth can't share a linear
 * scale), and the bar fills each segment linearly between its two stations.
 */
export function stationFill(meters, distances) {
  const stops = [0, ...distances]
  const gap = 100 / (stops.length - 1)
  for (let i = 1; i < stops.length; i++) {
    if (meters < stops[i]) return (i - 1 + (meters - stops[i - 1]) / (stops[i] - stops[i - 1])) * gap
  }
  return 100
}
