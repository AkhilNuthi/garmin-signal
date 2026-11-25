// Pure helpers for the Explorer map: tile geometry and GeoJSON builders (no MapLibre here).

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
