import { useEffect, useRef, useState } from 'react'
import { ErrorState, Skeleton } from '../../components/ui/index.jsx'
import { blockRing, boundsOf, collection, gapGeoJSON, linesGeoJSON, squareGeoJSON, tileCorners, tilesGeoJSON, zonesGeoJSON } from './explorerMath.js'
import styles from './explorer.module.css'

// The map always uses a dark palette: the glow of overlapping routes reads best on it, in either app theme.
const C = { bg: '#11150f', lime: '#d4fa45', orange: '#eb6834', ink: '#f3f4ef', zone: '#e87ba4', home: '#9a9f97' }
// No third-party requests unless the viewer opts into streets (OpenFreeMap: free, no key).
const OFFLINE_STYLE = { version: 8, sources: {}, layers: [{ id: 'bg', type: 'background', paint: { 'background-color': C.bg } }] }
export const STREETS_STYLE = 'https://tiles.openfreemap.org/styles/dark'

const SOURCES = ['home', 'tiles', 'square', 'gap', 'heat', 'track', 'zones', 'draft']
const GROUPS = {
  tiles: ['tiles-fill', 'tiles-fresh', 'tiles-edge'],
  square: ['square-line', 'gap-line'],
  heat: ['heat-glow', 'heat-core'],
}

function webglAvailable() {
  try {
    const canvas = document.createElement('canvas')
    return Boolean(canvas.getContext('webgl2') || canvas.getContext('webgl'))
  } catch {
    return false
  }
}

function addOverlays(map) {
  for (const id of SOURCES) if (!map.getSource(id)) map.addSource(id, { type: 'geojson', data: collection([]) })
  const layers = [
    { id: 'home-line', type: 'line', source: 'home', paint: { 'line-color': C.home, 'line-width': 1, 'line-dasharray': [2, 2], 'line-opacity': 0.7 } },
    { id: 'tiles-fill', type: 'fill', source: 'tiles', paint: { 'fill-color': C.lime, 'fill-opacity': ['case', ['get', 'cluster'], 0.22, 0.1] } },
    { id: 'tiles-fresh', type: 'fill', source: 'tiles', filter: ['==', ['get', 'fresh'], true], paint: { 'fill-color': C.lime, 'fill-opacity': 0.3 } },
    { id: 'tiles-edge', type: 'line', source: 'tiles', paint: { 'line-color': C.lime, 'line-width': 0.5, 'line-opacity': 0.25 } },
    { id: 'gap-line', type: 'line', source: 'gap', paint: { 'line-color': C.ink, 'line-width': 1, 'line-dasharray': [2, 2], 'line-opacity': 0.6 } },
    { id: 'square-line', type: 'line', source: 'square', paint: { 'line-color': C.ink, 'line-width': 2 } },
    { id: 'heat-glow', type: 'line', source: 'heat', layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: { 'line-color': C.orange, 'line-width': 6, 'line-blur': 4, 'line-opacity': 0.14 } },
    { id: 'heat-core', type: 'line', source: 'heat', layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: { 'line-color': C.lime, 'line-width': 1.4, 'line-opacity': 0.35 } },
    { id: 'track-line', type: 'line', source: 'track', layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: { 'line-color': C.ink, 'line-width': 3 } },
    { id: 'zones-fill', type: 'fill', source: 'zones', paint: { 'fill-color': C.zone, 'fill-opacity': 0.12 } },
    { id: 'zones-line', type: 'line', source: 'zones', paint: { 'line-color': C.zone, 'line-width': 1.5, 'line-dasharray': [3, 2] } },
    { id: 'draft-line', type: 'line', source: 'draft', paint: { 'line-color': C.zone, 'line-width': 2 } },
  ]
  for (const layer of layers) if (!map.getLayer(layer.id)) map.addLayer(layer)
}

function usePrefersReducedMotion() {
  const [reduced, setReduced] = useState(() => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true)
  useEffect(() => {
    const media = window.matchMedia?.('(prefers-reduced-motion: reduce)')
    if (!media) return undefined
    const onChange = () => setReduced(media.matches)
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [])
  return reduced
}

/**
 * MapLibre map of visited tiles, the route heatmap, one highlighted track and privacy zones.
 * MapLibre itself is downloaded only when this component mounts.
 */
export default function ExplorerMap({ tiles, lines = [], track, zones = [], draftZone, homeOutline, layers, streets, placing, onPick, height = 460 }) {
  const container = useRef(null)
  const mapRef = useRef(null)
  const libRef = useRef(null)
  const labelRef = useRef(null)
  const fitted = useRef(false)
  const pickRef = useRef(onPick)
  const [status, setStatus] = useState(() => (webglAvailable() ? 'loading' : 'nowebgl'))
  const [styleVersion, setStyleVersion] = useState(0)
  const reduced = usePrefersReducedMotion()
  useEffect(() => { pickRef.current = placing ? onPick : null }, [placing, onPick])

  // Create the map once.
  useEffect(() => {
    if (status === 'nowebgl') return undefined
    let cancelled = false
    Promise.all([import('maplibre-gl'), import('maplibre-gl/dist/maplibre-gl.css')]).then(([lib]) => {
      if (cancelled || !container.current) return
      const maplibregl = lib.default ?? lib
      libRef.current = maplibregl
      const map = new maplibregl.Map({
        container: container.current, style: streets ? STREETS_STYLE : OFFLINE_STYLE, center: [0, 20], zoom: 1.5,
        attributionControl: streets ? { compact: true } : false, dragRotate: false, pitchWithRotate: false,
      })
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
      map.on('style.load', () => { addOverlays(map); setStyleVersion(v => v + 1) })
      map.on('click', e => pickRef.current?.({ lat: e.lngLat.lat, lon: e.lngLat.lng }))
      map.on('error', e => { if (!map.isStyleLoaded()) console.warn('map style failed', e?.error?.message) })
      const observer = new ResizeObserver(() => map.resize())
      observer.observe(container.current)
      map.once('remove', () => observer.disconnect())
      mapRef.current = map
      setStatus('ready')
    }).catch(() => !cancelled && setStatus('failed'))
    return () => {
      cancelled = true
      mapRef.current?.remove()
      mapRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Swap the basemap; overlays are re-added on style.load.
  const firstStyle = useRef(true)
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    if (firstStyle.current) { firstStyle.current = false; return }
    map.setStyle(streets ? STREETS_STYLE : OFFLINE_STYLE)
  }, [streets, status])

  // Push data into sources whenever it (or the style) changes.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !styleVersion) return
    const z = tiles?.zoom ?? 14
    const data = {
      home: homeOutline ? collection([{ type: 'Feature', geometry: homeOutline, properties: {} }]) : collection([]),
      tiles: tilesGeoJSON(tiles?.tiles ?? [], z),
      square: squareGeoJSON(tiles?.max_square, z),
      gap: gapGeoJSON(tiles?.gap, z),
      heat: linesGeoJSON(lines),
      track: linesGeoJSON((track?.lines ?? []).map(coords => ({ coords }))),
      zones: zonesGeoJSON(zones),
      draft: draftZone ? zonesGeoJSON([draftZone]) : collection([]),
    }
    for (const [id, value] of Object.entries(data)) map.getSource(id)?.setData(value)

    labelRef.current?.remove()
    labelRef.current = null
    const sq = tiles?.max_square
    if (sq?.size && layers.square && libRef.current) {
      const el = document.createElement('span')
      el.className = styles.squareLabel
      el.textContent = `${sq.size}×${sq.size}`
      const northWest = blockRing(sq.x, sq.y, z, sq.size)[0]
      labelRef.current = new libRef.current.Marker({ element: el, anchor: 'bottom-left' }).setLngLat(northWest).addTo(map)
    }

    const focus = track?.lines?.length ? track.lines.flat() : null
    const all = focus ?? (tiles?.tiles?.length ? tileCorners(tiles.tiles, z) : lines.flatMap(l => l.coords))
    const bounds = boundsOf(all)
    if (bounds && (!fitted.current || focus)) {
      map.fitBounds(bounds, { padding: 40, duration: fitted.current && !reduced ? 600 : 0, maxZoom: 15 })
      fitted.current = true
    }
  }, [styleVersion, tiles, lines, track, zones, draftZone, homeOutline, layers.square, reduced])

  // Layer toggles.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !styleVersion) return
    for (const [group, ids] of Object.entries(GROUPS)) {
      for (const id of ids) if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', layers[group] ? 'visible' : 'none')
    }
  }, [styleVersion, layers])

  // Gently pulse tiles first visited in the last 7 days (off with reduced motion).
  useEffect(() => {
    const map = mapRef.current
    if (!map || !styleVersion || reduced) return undefined
    let frame
    const tick = t => {
      if (map.getLayer('tiles-fresh')) map.setPaintProperty('tiles-fresh', 'fill-opacity', 0.18 + 0.2 * (0.5 + 0.5 * Math.sin(t / 450)))
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [styleVersion, reduced])

  useEffect(() => {
    if (mapRef.current) mapRef.current.getCanvas().style.cursor = placing ? 'crosshair' : ''
  }, [placing, status])

  if (status === 'nowebgl') {
    return <ErrorState error={{ message: 'This browser cannot draw the map (WebGL is off or unsupported). Your Explorer numbers are below.' }} />
  }
  if (status === 'failed') return <ErrorState error={{ message: 'The map could not be loaded.' }} />
  return (
    <div className={styles.mapWrap} style={{ height }}>
      {status === 'loading' && <Skeleton height={height} className={styles.mapSkeleton} />}
      <div ref={container} className={styles.map} role="region" aria-label="Explorer map of visited tiles and routes" />
    </div>
  )
}
