import { describe, expect, it } from 'vitest'
import { addDays, addMonths, daysBetween, monthGrid, startOfWeek, toISODate } from './dates.js'

describe('dates (run with TZ=Asia/Kolkata, ahead of UTC)', () => {
  it('formats local calendar dates without shifting the day', () => {
    // 00:30 IST is still the previous day in UTC; toISOString() would return the 16th.
    expect(toISODate(new Date(2026, 10, 17, 0, 30))).toBe('2026-11-17')
  })

  it('adds days across month and year boundaries', () => {
    expect(addDays('2026-11-30', 1)).toBe('2026-12-01')
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01')
    expect(addDays('2028-03-01', -1)).toBe('2028-02-29')
  })

  it('finds the Monday of a week, including Sundays', () => {
    expect(startOfWeek('2026-11-22')).toBe('2026-11-16') // Sunday → previous Monday
    expect(startOfWeek('2026-11-16')).toBe('2026-11-16')
  })

  it('counts days and steps months', () => {
    expect(daysBetween('2026-11-01', '2026-11-17')).toBe(16)
    expect(addMonths('2026-12', 1)).toBe('2027-01')
    expect(addMonths('2026-01', -1)).toBe('2025-12')
  })

  it('builds a Monday-first month grid padded to whole weeks', () => {
    const grid = monthGrid('2026-11') // 1 Nov 2026 is a Sunday
    expect(grid[0].slice(0, 6)).toEqual([null, null, null, null, null, null])
    expect(grid[0][6]).toBe('2026-11-01')
    expect(grid.flat().filter(Boolean)).toHaveLength(30)
    expect(grid.every(week => week.length === 7)).toBe(true)
    expect(monthGrid('2028-02').flat().filter(Boolean)).toHaveLength(29)
  })
})
