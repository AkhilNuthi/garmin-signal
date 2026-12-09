import { useEffect, useRef, useState } from 'react'

const QUERY = '(prefers-reduced-motion: reduce)'
const PLAY_MS = 10_000 // a full replay, whatever the span: short enough for a screen recording
const STEPS = 12 // discrete jumps with reduced motion
const STEP_MS = 700

export function usePrefersReducedMotion() {
  const [reduced, setReduced] = useState(() => window.matchMedia?.(QUERY).matches === true)
  useEffect(() => {
    const media = window.matchMedia?.(QUERY)
    if (!media) return undefined
    const onChange = () => setReduced(media.matches)
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [])
  return reduced
}

/**
 * Unlock replay over `days` days: `day` is null when off (the map shows everything), else 0…days.
 * Plays smoothly in about ten seconds, or in a dozen discrete steps when the viewer prefers reduced motion.
 */
export function useReplay(days) {
  const [day, setDay] = useState(null)
  const [playing, setPlaying] = useState(false)
  const reduced = usePrefersReducedMotion()
  const from = useRef(0)

  useEffect(() => {
    if (!playing || !days) return undefined
    const done = () => { setDay(days); setPlaying(false) }
    if (reduced) {
      const step = Math.max(1, Math.ceil(days / STEPS))
      const timer = setInterval(() => setDay(d => {
        const next = Math.min(days, (d ?? 0) + step)
        if (next >= days) setPlaying(false)
        return next
      }), STEP_MS)
      return () => clearInterval(timer)
    }
    let frame
    let t0 = null
    const tick = t => {
      t0 ??= t
      const next = from.current + Math.floor(((t - t0) / PLAY_MS) * days)
      if (next >= days) return done()
      setDay(next)
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [playing, days, reduced])

  return {
    day,
    playing,
    active: day != null,
    play: () => {
      const start = day == null || day >= days ? 0 : day
      from.current = start
      setDay(start)
      setPlaying(true)
    },
    pause: () => setPlaying(false),
    seek: d => { setPlaying(false); setDay(d) },
    reset: () => { setPlaying(false); setDay(null) },
  }
}
