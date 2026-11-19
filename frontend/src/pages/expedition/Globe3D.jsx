import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { geoCircle, geoGraticule10, geoOrthographic, geoPath } from 'd3-geo'
import { feature } from 'topojson-client'
import landTopology from 'world-atlas/land-110m.json'
import { antipode, easeInOut, isVisible, lonDelta, rewindForD3, rotationFor, routeCoordinates, subsolarPoint, walkerAt } from './globeMath.js'

const LAND = feature(landTopology, landTopology.objects.land)
const GRATICULE = geoGraticule10()
const SPHERE = { type: 'Sphere' }
const FALLBACK_HOME = [0, 0]
const FLY_MS = 2600
const RETURN_MS = 1200
const IDLE_RETURN_MS = 3500
const SWAY_DEG = 10
const SWAY_PERIOD_MS = 16000
const DRAG_DEG_PER_PX = 0.4
const KEY_STEP_DEG = 12
const ACCENT = '#d4fa45'

const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v))

function usePrefersReducedMotion() {
  const query = '(prefers-reduced-motion: reduce)'
  const [reduced, setReduced] = useState(() => typeof window !== 'undefined' && window.matchMedia?.(query).matches === true)
  useEffect(() => {
    const media = window.matchMedia?.(query)
    if (!media) return undefined
    const onChange = () => setReduced(media.matches)
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [])
  return reduced
}

/**
 * Orthographic globe (d3-geo) showing the walk as a great circle that leaves home heading east.
 * Everything on the far hemisphere is clipped at the horizon. On load the camera flies along the
 * route to the walker, then sways gently around it. Drag (with inertia) or use the arrow keys to
 * look around; double-click or press Enter to fly back. prefers-reduced-motion turns off every
 * automatic movement.
 */
export function Globe3D({ home, lapProgress = 0, laps = 0, outlines: rawOutlines, size = 280 }) {
  const outlines = useMemo(() => rawOutlines && {
    city: rewindForD3(rawOutlines.city), state: rewindForD3(rawOutlines.state), country: rewindForD3(rawOutlines.country),
  }, [rawOutlines])
  const id = useId().replace(/:/g, '')
  const reduced = usePrefersReducedMotion()
  const homeLon = home?.lon ?? FALLBACK_HOME[0]
  const homeLat = home?.lat ?? FALLBACK_HOME[1]
  const start = useMemo(() => [homeLon, homeLat], [homeLon, homeLat])
  const fraction = clamp(lapProgress, 0, 1)
  const restRotation = useMemo(() => rotationFor(walkerAt(start, fraction)), [start, fraction])

  const [view, setView] = useState(() => ({ rotation: restRotation, drawn: fraction }))
  const viewRef = useRef(view)
  const motion = useRef({ mode: 'rest', t0: 0, from: null, velocity: [0, 0], idleSince: 0, pointer: null })

  const commit = useCallback(next => {
    viewRef.current = next
    setView(next)
  }, [])

  const flyHome = useCallback(() => {
    if (reduced) {
      commit({ rotation: restRotation, drawn: fraction })
      return
    }
    motion.current = { ...motion.current, mode: 'return', t0: performance.now(), from: viewRef.current.rotation }
  }, [commit, fraction, reduced, restRotation])

  // Animation loop: fly along the route → sway → (user input) → inertia → idle → return.
  useEffect(() => {
    if (reduced) {
      viewRef.current = { rotation: restRotation, drawn: fraction }
      motion.current.mode = 'static'
      const frame = requestAnimationFrame(() => setView(viewRef.current))
      return () => cancelAnimationFrame(frame)
    }
    motion.current = { ...motion.current, mode: 'fly', t0: performance.now() }
    let frame
    const tick = now => {
      const m = motion.current
      const current = viewRef.current
      if (m.mode === 'fly') {
        const e = easeInOut(clamp((now - m.t0) / FLY_MS, 0, 1))
        const drawn = fraction * e
        commit({ rotation: rotationFor(walkerAt(start, drawn)), drawn })
        if (e >= 1) Object.assign(m, { mode: 'sway', t0: now })
      } else if (m.mode === 'sway') {
        const swing = SWAY_DEG * Math.sin((2 * Math.PI * (now - m.t0)) / SWAY_PERIOD_MS)
        commit({ rotation: [restRotation[0] + swing, restRotation[1], 0], drawn: fraction })
      } else if (m.mode === 'inertia') {
        const [vx, vy] = m.velocity
        const [x, y] = current.rotation
        commit({ ...current, rotation: [x + vx, clamp(y + vy, -80, 80), 0] })
        m.velocity = [vx * 0.93, vy * 0.93]
        if (Math.hypot(...m.velocity) < 0.02) Object.assign(m, { mode: 'idle', idleSince: now })
      } else if (m.mode === 'idle') {
        if (now - m.idleSince > IDLE_RETURN_MS) Object.assign(m, { mode: 'return', t0: now, from: current.rotation })
      } else if (m.mode === 'return') {
        const e = easeInOut(clamp((now - m.t0) / RETURN_MS, 0, 1))
        const [fx, fy] = m.from
        commit({ drawn: fraction, rotation: [fx + lonDelta(fx, restRotation[0]) * e, fy + (restRotation[1] - fy) * e, 0] })
        if (e >= 1) Object.assign(m, { mode: 'sway', t0: now })
      }
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [commit, fraction, reduced, restRotation, start])

  const onPointerDown = event => {
    event.currentTarget.setPointerCapture?.(event.pointerId)
    motion.current = { ...motion.current, mode: 'drag', pointer: [event.clientX, event.clientY], velocity: [0, 0] }
  }
  const onPointerMove = event => {
    const m = motion.current
    if (m.mode !== 'drag' || !m.pointer) return
    const k = (DRAG_DEG_PER_PX * 280) / size
    const dx = (event.clientX - m.pointer[0]) * k
    const dy = (event.clientY - m.pointer[1]) * k
    const [x, y] = viewRef.current.rotation
    m.pointer = [event.clientX, event.clientY]
    m.velocity = [dx, -dy]
    commit({ ...viewRef.current, rotation: [x + dx, clamp(y - dy, -80, 80), 0] })
  }
  const onPointerUp = () => {
    const m = motion.current
    if (m.mode !== 'drag') return
    Object.assign(m, { mode: reduced ? 'static' : 'inertia', pointer: null, idleSince: performance.now() })
  }
  const onKeyDown = event => {
    const moves = { ArrowLeft: [KEY_STEP_DEG, 0], ArrowRight: [-KEY_STEP_DEG, 0], ArrowUp: [0, -KEY_STEP_DEG], ArrowDown: [0, KEY_STEP_DEG] }
    if (event.key === 'Enter' || event.key === 'Home') {
      event.preventDefault()
      flyHome()
    } else if (moves[event.key]) {
      event.preventDefault()
      const [x, y] = viewRef.current.rotation
      motion.current = { ...motion.current, mode: reduced ? 'static' : 'idle', idleSince: performance.now() }
      commit({ ...viewRef.current, rotation: [x + moves[event.key][0], clamp(y + moves[event.key][1], -80, 80), 0] })
    }
  }

  const c = size / 2
  const r = size * 0.4
  const projection = geoOrthographic().scale(r).translate([c, c]).clipAngle(90).rotate(view.rotation).precision(0.4)
  const path = geoPath(projection)
  const night = useMemo(() => geoCircle().center(antipode(subsolarPoint(new Date()))).radius(90)(), [])
  const fullRoute = useMemo(() => ({ type: 'LineString', coordinates: routeCoordinates(start, 1) }), [start])
  const trail = { type: 'LineString', coordinates: routeCoordinates(start, view.drawn) }
  const walker = walkerAt(start, view.drawn)
  const walkerXY = isVisible(walker, view.rotation) ? projection(walker) : null
  const homeXY = home && isVisible(start, view.rotation) ? projection(start) : null
  const pct = (fraction * 100).toFixed(1)

  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} tabIndex={0} role="img" aria-roledescription="interactive globe"
      aria-label={`Globe: ${pct}% of lap ${laps + 1} walked${home ? ` from ${home.name}` : ''}. Drag or use arrow keys to rotate, Enter to return to your walker.`}
      style={{ flex: 'none', maxWidth: '100%', height: 'auto', overflow: 'visible', touchAction: 'none', cursor: 'grab', outline: 'none' }}
      onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} onPointerCancel={onPointerUp}
      onDoubleClick={flyHome} onKeyDown={onKeyDown}>
      <defs>
        <radialGradient id={`${id}-ocean`} cx="38%" cy="32%" r="75%">
          <stop offset="0%" stopColor="#4f9bf5" />
          <stop offset="55%" stopColor="#1c58b5" />
          <stop offset="100%" stopColor="#0a1f52" />
        </radialGradient>
        <radialGradient id={`${id}-glow`} cx="50%" cy="50%" r="50%">
          <stop offset="78%" stopColor="#5aa7ff" stopOpacity="0.4" />
          <stop offset="100%" stopColor="#5aa7ff" stopOpacity="0" />
        </radialGradient>
        <radialGradient id={`${id}-shade`} cx="38%" cy="32%" r="80%">
          <stop offset="55%" stopColor="#000" stopOpacity="0" />
          <stop offset="100%" stopColor="#000" stopOpacity="0.35" />
        </radialGradient>
      </defs>
      <circle cx={c} cy={c} r={r * 1.14} fill={`url(#${id}-glow)`} />
      <path d={path(SPHERE)} fill={`url(#${id}-ocean)`} />
      <path d={path(GRATICULE)} fill="none" stroke="rgba(255,255,255,0.12)" strokeWidth="0.6" />
      <path d={path(LAND)} fill="#7ee0a4" fillOpacity="0.88" stroke="#5fc489" strokeWidth="0.4" />
      {outlines?.country && <path d={path(outlines.country)} fill="#ffffff" fillOpacity="0.1" stroke="#ffffff" strokeOpacity="0.75" strokeWidth="0.9" />}
      {outlines?.state && <path d={path(outlines.state)} fill={ACCENT} fillOpacity="0.16" stroke={ACCENT} strokeOpacity="0.8" strokeWidth="0.9" />}
      {outlines?.city && <path d={path(outlines.city)} fill={ACCENT} fillOpacity="0.55" stroke={ACCENT} strokeWidth="1" />}
      <path d={path(night)} fill="#020617" fillOpacity="0.38" />
      <path d={path(SPHERE)} fill={`url(#${id}-shade)`} />
      <path d={path(fullRoute)} fill="none" stroke={laps > 0 ? ACCENT : '#ffffff'} strokeOpacity={laps > 0 ? 0.45 : 0.35}
        strokeWidth="1.2" strokeDasharray={laps > 0 ? undefined : '3 4'} />
      <path d={path(trail)} fill="none" stroke={ACCENT} strokeWidth="3" strokeLinecap="round"
        style={{ filter: 'drop-shadow(0 0 5px rgba(212,250,69,0.75))' }} />
      {homeXY && <circle cx={homeXY[0]} cy={homeXY[1]} r="4" fill="#0d1233" stroke="#ffffff" strokeWidth="2" />}
      {walkerXY && (
        <g>
          <circle cx={walkerXY[0]} cy={walkerXY[1]} r="11" fill="none" stroke={ACCENT} opacity="0.5" className="globe-pulse" />
          <circle cx={walkerXY[0]} cy={walkerXY[1]} r="6.5" fill={ACCENT} stroke="#0d1233" strokeWidth="2.5" />
        </g>
      )}
      <path d={path(SPHERE)} fill="none" stroke="rgba(255,255,255,0.3)" />
      {laps > 0 && (
        <text x={c} y={size - 6} textAnchor="middle" fill={ACCENT} fontSize="12" fontWeight="700">Lap {laps + 1}</text>
      )}
    </svg>
  )
}
