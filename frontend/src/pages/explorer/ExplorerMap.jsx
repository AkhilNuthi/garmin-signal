import { useEffect, useMemo, useRef, useState } from 'react'
import { ErrorState, Skeleton } from '../../components/ui/index.jsx'
import {
  blockRing, boundsOf, collection, gapGeoJSON, linesGeoJSON, squareGeoJSON, targetsGeoJSON, tileBounds, tileCorners, tilesGeoJSON, zonesGeoJSON,
} from './explorerMath.js'
import styles from './explorer.module.css'
import { usePrefersReducedMotion } from './useReplay.js'

// The map always uses a dark palette: the glow of overlapping routes reads best on it, in either app theme.
const C = { bg: '#11150f', lime: '#d4fa45', orange: '#eb6834', ink: '#f3f4ef', zone: '#e87ba4', home: '#9a9f97' }
// No third-party requests unless the viewer opts into streets (OpenFreeMap: free, no key).
const OFFLINE_STYLE = { version: 8, sources: {}, layers: [{ id: 'bg', type: 'background', paint: { 'background-color': C.bg } }] }
export const STREETS_STYLE = 'https://tiles.openfreemap.org/styles/dark'

const SOURCES = ['home', 'tiles', 'square', 'gap', 'targets', 'heat', 'track', 'zones', 'draft']
const GROUPS = {
  tiles: ['tiles-fill', 'tiles-fresh', 'tiles-edge'],
  square: ['square-line', 'gap-line'],
  heat: ['heat-glow', 'heat-core'],
  targets: ['targets-fill', 'targets-line'],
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
    { id: 'targets-fill', type: 'fill', source: 'targets',
      paint: { 'fill-color': C.orange, 'fill-opacity': ['case', ['==', ['get', 'kind'], 'square'], 0.32, 0.16] } },
    { id: 'targets-line', type: 'line', source: 'targets', paint: { 'line-color': C.orange, 'line-width': 1.5, 'line-opacity': 0.9 } },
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

/**
 * MapLibre map of visited tiles, the route heatmap, one highlighted track and privacy zones.
 * MapLibre itself is downloaded only when this component mounts.
 */
export default function ExplorerMap({ tiles, lines = [], track, zones = [], draftZone, homeOutline, layers, streets, placing, onPick, flyTo, height = 460 }) {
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

  // GeoJSON per source, rebuilt only when its input changes (the unlock replay updates tiles and lines many times a second).
  const z = tiles?.zoom ?? 14
  const homeData = useMemo(() => collection(homeOutline ? [{ type: 'Feature', geometry: homeOutline, properties: {} }] : []), [homeOutline])
  const tileData = useMemo(() => tilesGeoJSON(tiles?.tiles ?? [], z), [tiles?.tiles, z])
  const squareData = useMemo(() => squareGeoJSON(tiles?.max_square, z), [tiles?.max_square, z])
  const gapData = useMemo(() => gapGeoJSON(tiles?.gap, z), [tiles?.gap, z])
  const targetData = useMemo(() => targetsGeoJSON(tiles?.targets, z), [tiles?.targets, z])
  const heatData = useMemo(() => linesGeoJSON(lines), [lines])
  const trackData = useMemo(() => linesGeoJSON((track?.lines ?? []).map(coords => ({ coords }))), [track])
  const zoneData = useMemo(() => zonesGeoJSON(zones), [zones])
  const draftData = useMemo(() => (draftZone ? zonesGeoJSON([draftZone]) : collection([])), [draftZone])
  const pushed = useRef({})

  // Push data into sources whenever it (or the style) changes.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !styleVersion) return
    const data = {
      home: homeData, tiles: tileData, square: squareData, gap: gapData, targets: targetData, heat: heatData, track: trackData, zones: zoneData, draft: draftData,
    }
    if (pushed.current.style !== styleVersion) pushed.current = { style: styleVersion }
    for (const [id, value] of Object.entries(data)) {
      if (pushed.current[id] !== value) map.getSource(id)?.setData(value)
      pushed.current[id] = value
    }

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

    // Fit once to everything, then to each newly opened track (not on every replay frame).
    const focus = track?.lines?.length && fitted.current !== track ? track.lines.flat() : null
    if (fitted.current && !focus) return
    const targets = tiles?.targets ? [...tiles.targets.square, ...tiles.targets.nearest] : []
    const bounds = boundsOf(focus ?? (tiles?.tiles?.length ? tileCorners([...tiles.tiles, ...targets], z) : lines.flatMap(l => l.coords)))
    if (bounds) {
      map.fitBounds(bounds, { padding: 40, duration: fitted.current && !reduced ? 600 : 0, maxZoom: 15 })
      fitted.current = focus ? track : true
    }
  }, [styleVersion, homeData, tileData, squareData, gapData, targetData, heatData, trackData, zoneData, draftData, tiles, lines, track, z, layers.square, reduced])

  // Zoom to a tile picked from the targets list.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !styleVersion || !flyTo) return
    const [w, s, e, n] = tileBounds(flyTo.x, flyTo.y, tiles?.zoom ?? 14)
    map.fitBounds([[w, s], [e, n]], { padding: 120, duration: reduced ? 0 : 800, maxZoom: 13 })
  }, [flyTo, styleVersion, tiles?.zoom, reduced])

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
