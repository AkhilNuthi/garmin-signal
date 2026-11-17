// @ts-check

/**
 * Linear scale mapping [d0, d1] → [r0, r1].
 * @param {[number, number]} domain @param {[number, number]} range
 */
export function linear([d0, d1], [r0, r1]) {
  const span = d1 - d0 || 1
  return (/** @type {number} */ v) => r0 + ((v - d0) / span) * (r1 - r0)
}

/**
 * Rounded axis ticks covering [min, max].
 * @param {number} min @param {number} max @param {number} [count]
 * @returns {number[]}
 */
export function niceTicks(min, max, count = 4) {
  if (!Number.isFinite(min) || !Number.isFinite(max)) return []
  if (min === max) max = min + 1
  const raw = (max - min) / count
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map(f => f * magnitude).find(s => s >= raw) ?? raw
  const start = Math.floor(min / step) * step
  const ticks = []
  for (let v = start; v <= max + step * 0.5; v += step) ticks.push(Number(v.toFixed(10)))
  return ticks
}

/** Clamp into [0, 1]. @param {number} v */
export const clamp01 = v => Math.max(0, Math.min(1, v))
