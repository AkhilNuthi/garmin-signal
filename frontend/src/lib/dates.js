// @ts-check
// All calendar dates are handled as local "YYYY-MM-DD" strings built from local date
// parts. Never use toISOString() for a calendar date: it converts to UTC and shifts
// the day for any timezone ahead of UTC (e.g. IST).

/** @param {Date} date */
export function toISODate(date) {
  const y = date.getFullYear()
  const m = String(date.getMonth() + 1).padStart(2, '0')
  const d = String(date.getDate()).padStart(2, '0')
  return `${y}-${m}-${d}`
}

/** @param {string} iso */
export function parseISODate(iso) {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return new Date(y, m - 1, d, 12) // noon avoids DST edge cases
}

export function todayISO() {
  return toISODate(new Date())
}

/** @param {string} iso @param {number} days */
export function addDays(iso, days) {
  const date = parseISODate(iso)
  date.setDate(date.getDate() + days)
  return toISODate(date)
}

/** @param {string} a @param {string} b */
export function daysBetween(a, b) {
  return Math.round((parseISODate(b).getTime() - parseISODate(a).getTime()) / 86_400_000)
}

/** Monday of the week containing iso. @param {string} iso */
export function startOfWeek(iso) {
  const day = (parseISODate(iso).getDay() + 6) % 7
  return addDays(iso, -day)
}

/** "YYYY-MM" of a date. @param {string} iso */
export function monthOf(iso) {
  return iso.slice(0, 7)
}

/** @param {string} month "YYYY-MM" @param {number} delta */
export function addMonths(month, delta) {
  const [y, m] = month.split('-').map(Number)
  const date = new Date(y, m - 1 + delta, 1, 12)
  return toISODate(date).slice(0, 7)
}

/**
 * Calendar grid for a month, Monday-first, padded with nulls to whole weeks.
 * @param {string} month "YYYY-MM"
 * @returns {(string|null)[][]}
 */
export function monthGrid(month) {
  const [y, m] = month.split('-').map(Number)
  const first = new Date(y, m - 1, 1, 12)
  const daysInMonth = new Date(y, m, 0).getDate()
  const lead = (first.getDay() + 6) % 7
  const cells = [...Array(lead).fill(null)]
  for (let d = 1; d <= daysInMonth; d++) cells.push(`${month}-${String(d).padStart(2, '0')}`)
  while (cells.length % 7) cells.push(null)
  const weeks = []
  for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7))
  return weeks
}

export const WEEKDAYS_SHORT = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
