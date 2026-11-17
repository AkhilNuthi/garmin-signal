import { describe, expect, it } from 'vitest'
import { formatCompact, formatDuration, formatGap, formatHours, formatPace, formatTime, humanizeLabel, timeToSeconds } from './format.js'
import { niceTicks } from './scales.js'

describe('format', () => {
  it('formats race times, durations and sleep', () => {
    expect(formatTime(3240)).toBe('54:00')
    expect(formatTime(4000)).toBe('1:06:40')
    expect(formatTime(null)).toBe('—')
    expect(formatDuration(5400)).toBe('1h 30m')
    expect(formatDuration(900)).toBe('15 min')
    expect(formatHours(25920)).toBe('7h 12m')
    expect(formatPace(330)).toBe('5:30 /km')
  })

  it('compacts large counts', () => {
    expect(formatCompact(6413)).toBe('6.4k')
    expect(formatCompact(48_000)).toBe('48k')
    expect(formatCompact(1_234_567)).toBe('1.23M')
    expect(formatCompact(50_000_000)).toBe('50.0M')
  })

  it('parses finish times strictly', () => {
    expect(timeToSeconds('25:10')).toBe(1510)
    expect(timeToSeconds('1:02:03')).toBe(3723)
    expect(timeToSeconds('25')).toBe(0)
    expect(timeToSeconds('25:75')).toBe(0)
    expect(timeToSeconds('a:b')).toBe(0)
  })

  it('humanises Garmin labels and gaps', () => {
    expect(humanizeLabel('AEROBIC_BASE')).toBe('Aerobic base')
    expect(formatGap(-45)).toBe('45 sec apart')
    expect(formatGap(150)).toBe('3 min apart')
  })
})

describe('scales', () => {
  it('produces rounded ticks that cover the domain', () => {
    const ticks = niceTicks(0, 9.3, 4)
    expect(ticks[0]).toBe(0)
    expect(ticks.at(-1)).toBeGreaterThanOrEqual(9.3)
    expect(new Set(ticks.slice(1).map((t, i) => +(t - ticks[i]).toFixed(6))).size).toBe(1)
  })
})
