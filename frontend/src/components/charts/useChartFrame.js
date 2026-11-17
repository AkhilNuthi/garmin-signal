import { useLayoutEffect, useRef, useState } from 'react'

/** Measure a container's width so charts draw in real pixels (no stretched strokes or text). */
export function useElementWidth(initial = 600) {
  const ref = useRef(null)
  const [width, setWidth] = useState(initial)
  useLayoutEffect(() => {
    const node = ref.current
    if (!node) return undefined
    const update = () => setWidth(Math.max(120, Math.floor(node.getBoundingClientRect().width)))
    update()
    if (typeof ResizeObserver === 'undefined') return undefined
    const observer = new ResizeObserver(update)
    observer.observe(node)
    return () => observer.disconnect()
  }, [])
  return [ref, width]
}
