// Pure helpers for the Explorer map: tile geometry and GeoJSON builders (no MapLibre here).
import { addDays, daysBetween } from '../../lib/dates.js'

/** [west, south, east, north] in degrees for a Web Mercator tile. */
export function tileBounds(x, y, z) {
  const n = 2 ** z
  const lat = yy => (Math.atan(Math.sinh(Math.PI * (1 - (2 * yy) / n))) * 180) / Math.PI
  return [(x / n) * 360 - 180, lat(y + 1), ((x + 1) / n) * 360 - 180, lat(y)]
}

/** Closed polygon ring for a block of tiles starting at (x, y), `w`×`h` tiles. */
export function blockRing(x, y, z, w = 1, h = w) {
  const [west, , , north] = tileBounds(x, y, z)
  const [, south, east] = tileBounds(x + w - 1, y + h - 1, z)
  return [[west, north], [east, north], [east, south], [west, south], [west, north]]
}

const feature = (geometry, properties = {}) => ({ type: 'Feature', geometry, properties })
export const collection = features => ({ type: 'FeatureCollection', features })

export function tilesGeoJSON(tiles, z) {
  return collection(tiles.map(t => feature({ type: 'Polygon', coordinates: [blockRing(t.x, t.y, z)] },
    { cluster: Boolean(t.cluster), fresh: Boolean(t.new), visits: t.visits })))
}

export function squareGeoJSON(square, z) {
  if (!square?.size) return collection([])
  return collection([feature({ type: 'Polygon', coordinates: [blockRing(square.x, square.y, z, square.size)] }, { size: square.size })])
}

export function gapGeoJSON(gap, z) {
  if (!gap) return collection([])
  return collection(gap.missing.map(([x, y]) => feature({ type: 'Polygon', coordinates: [blockRing(x, y, z)] })))
}

/** Next-square tiles (`kind: 'square'`) and the nearest new tiles (`kind: 'near'`) as tile polygons. */
export function targetsGeoJSON(targets, z) {
  if (!targets) return collection([])
  const seen = new Set()
  return collection([...targets.square.map(t => ({ ...t, kind: 'square' })), ...targets.nearest.map(t => ({ ...t, kind: 'near' }))]
    .filter(t => !seen.has(`${t.x},${t.y}`) && seen.add(`${t.x},${t.y}`))
    .map(t => feature({ type: 'Polygon', coordinates: [blockRing(t.x, t.y, z)] }, { kind: t.kind })))
}

/** Heatmap or track lines ([lon, lat] arrays) as one MultiLineString feature per entry. */
export function linesGeoJSON(lines) {
  return collection(lines.filter(l => l.coords?.length >= 2)
    .map(l => feature({ type: 'LineString', coordinates: l.coords }, { sport: l.sport, activity: l.activity_id })))
}

/** Approximate circle polygon (privacy zone) of `radius` metres. */
export function circleRing(lon, lat, radius, steps = 64) {
  const dLat = radius / 111_320
  const dLon = radius / (111_320 * Math.cos((lat * Math.PI) / 180))
  const ring = Array.from({ length: steps }, (_, i) => {
    const a = (2 * Math.PI * i) / steps
    return [lon + dLon * Math.cos(a), lat + dLat * Math.sin(a)]
  })
  return [...ring, ring[0]]
}

export function zonesGeoJSON(zones) {
  return collection(zones.map(z => feature({ type: 'Polygon', coordinates: [circleRing(z.lon, z.lat, z.radius_m)] }, { id: z.zone_id })))
}

/** [[west, south], [east, north]] covering every coordinate, or null. */
export function boundsOf(coords) {
  if (!coords.length) return null
  let [w, s, e, n] = [Infinity, Infinity, -Infinity, -Infinity]
  for (const [lon, lat] of coords) {
    w = Math.min(w, lon); e = Math.max(e, lon); s = Math.min(s, lat); n = Math.max(n, lat)
  }
  return [[w, s], [e, n]]
}

export function tileCorners(tiles, z) {
  return tiles.flatMap(t => {
    const [w, s, e, n] = tileBounds(t.x, t.y, z)
    return [[w, s], [e, n]]
  })
}

/** "≈ 6 weeks" style ETA for the next milestone. */
export function etaLabel(days) {
  if (days == null) return null
  if (days < 14) return `≈ ${days} day${days === 1 ? '' : 's'}`
  if (days < 120) return `≈ ${Math.round(days / 7)} weeks`
  return `≈ ${Math.round(days / 30)} months`
}

/** Largest fully visited N×N block of tiles ({x, y} objects): { size, x, y } with x, y the top-left tile. Mirrors tiles.max_square. */
export function maxSquare(tiles) {
  const side = new Map()
  let best = { size: 0, x: 0, y: 0 }
  for (const { x, y } of [...tiles].sort((a, b) => a.y - b.y || a.x - b.x)) {
    const s = 1 + Math.min(side.get(`${x - 1},${y}`) ?? 0, side.get(`${x},${y - 1}`) ?? 0, side.get(`${x - 1},${y - 1}`) ?? 0)
    side.set(`${x},${y}`, s)
    if (s > best.size) best = { size: s, x: x - s + 1, y: y - s + 1 }
  }
  return best
}

/**
 * The map as it stood at the end of `cutoff` (ISO date): tiles first visited by then, freshly unlocked ones
 * (the last `glowDays`) flagged `new`, the max square of what is shown, and the honest running count
 * (including tiles hidden by privacy zones, of which only first-visit dates are known).
 */
export function replayAt(tiles, hiddenDates, lines, cutoff, glowDays = 14) {
  const glowFrom = addDays(cutoff, -glowDays)
  const shown = tiles.filter(t => t.first_date <= cutoff).map(t => ({ ...t, cluster: false, new: t.first_date > glowFrom }))
  const square = maxSquare(shown)
  return {
    tiles: shown,
    count: shown.length + hiddenDates.filter(d => d <= cutoff).length,
    square: square.size ? square : null,
    lines: lines.filter(l => !l.date || l.date <= cutoff),
  }
}

/** First and last first-visit date, and the number of days between them (the scrubber range). */
export function replaySpan(tiles, hiddenDates = []) {
  const dates = [...tiles.map(t => t.first_date), ...hiddenDates].sort()
  if (!dates.length) return null
  return { start: dates[0], end: dates.at(-1), days: daysBetween(dates[0], dates.at(-1)) }
}

/** { since, until } for a year ('2026') and optional month (1–12), or null for all time. */
export function periodRange(year, month) {
  if (!year || year === 'all') return null
  if (!month || month === 'all') return { since: `${year}-01-01`, until: `${year}-12-31` }
  const mm = String(month).padStart(2, '0')
  const last = new Date(Number(year), Number(month), 0).getDate()
  return { since: `${year}-${mm}-01`, until: `${year}-${mm}-${last}` }
}

/** Years (newest first) and, per year, the months (1–12) that have a route, from heatmap lines' dates. */
export function routePeriods(lines) {
  const byYear = new Map()
  for (const { date } of lines) {
    if (!date) continue
    const [y, m] = [date.slice(0, 4), Number(date.slice(5, 7))]
    if (!byYear.has(y)) byYear.set(y, new Set())
    byYear.get(y).add(m)
  }
  return [...byYear.keys()].sort().reverse().map(year => ({ year, months: [...byYear.get(year)].sort((a, b) => a - b) }))
}
