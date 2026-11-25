import { geoMercator, geoPath } from 'd3-geo'
import { useMemo } from 'react'
import styles from './activity.module.css'

/** Small inline-SVG drawing of a route preview ([lon, lat] lines). No map tiles, no WebGL. */
export function RouteSketch({ lines, size = 64, color = '#d4fa45', label = 'Route' }) {
  const d = useMemo(() => {
    const shape = { type: 'MultiLineString', coordinates: lines.filter(l => l.length >= 2) }
    if (!shape.coordinates.length) return null
    const projection = geoMercator().fitExtent([[5, 5], [size - 5, size - 5]], shape)
    return geoPath(projection)(shape)
  }, [lines, size])
  if (!d) return null
  return (
    <svg className={styles.sketch} width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={label}>
      <path d={d} fill="none" stroke={color} strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
