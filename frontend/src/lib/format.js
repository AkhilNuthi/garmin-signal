// @ts-check
import { parseISODate, todayISO, addDays } from './dates.js'

const nf0 = new Intl.NumberFormat('en', { maximumFractionDigits: 0 })
const nf1 = new Intl.NumberFormat('en', { maximumFractionDigits: 1 })

/** @param {number|null|undefined} value @param {number} [digits] */
export function formatNumber(value, digits = 0) {
  if (value == null || !Number.isFinite(value)) return '—'
  return digits === 0 ? nf0.format(value) : digits === 1 ? nf1.format(value) : value.toFixed(digits)
}

/** Compact counts: 6413 → "6.4k", 1_234_567 → "1.23M". @param {number|null|undefined} value */
export function formatCompact(value) {
  if (value == null || !Number.isFinite(value)) return '—'
  const abs = Math.abs(value)
  if (abs >= 1e6) return `${(value / 1e6).toFixed(abs >= 1e7 ? 1 : 2)}M`
  if (abs >= 1e4) return `${(value / 1e3).toFixed(0)}k`
  if (abs >= 1e3) return `${(value / 1e3).toFixed(1)}k`
  return nf0.format(value)
}

/** Race-style time: 3240 → "54:00", 4000 → "1:06:40". @param {number|null|undefined} seconds */
export function formatTime(seconds) {
  if (seconds == null || !Number.isFinite(seconds)) return '—'
  const s = Math.round(seconds)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = String(s % 60).padStart(2, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${sec}` : `${m}:${sec}`
}

/** Session length: 5400 → "1h 30m", 900 → "15 min". @param {number|null|undefined} seconds */
export function formatDuration(seconds) {
  if (!seconds) return '—'
  const s = Math.round(seconds)
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  return h ? `${h}h ${String(m).padStart(2, '0')}m` : `${m} min`
}

/** Sleep-style hours: 25920 → "7h 12m". @param {number|null|undefined} seconds */
export function formatHours(seconds) {
  if (!seconds) return '—'
  const minutes = Math.round(seconds / 60)
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}m`
}

/** @param {number|null|undefined} meters @param {number} [digits] */
export function formatKm(meters, digits = 1) {
  if (meters == null || !Number.isFinite(meters)) return '—'
  return `${formatNumber(meters / 1000, digits)} km`
}

/** Pace from seconds per km: 330 → "5:30 /km". @param {number|null|undefined} secPerKm */
export function formatPace(secPerKm) {
  if (!secPerKm || !Number.isFinite(secPerKm)) return '—'
  return `${formatTime(secPerKm)} /km`
}

/** @param {string} iso @param {Intl.DateTimeFormatOptions} [options] */
export function formatDate(iso, options = { month: 'short', day: 'numeric' }) {
  return new Intl.DateTimeFormat('en', options).format(parseISODate(iso))
}

/** "Today", "Yesterday", "Mon 3 Nov". @param {string} iso */
export function formatRelativeDay(iso) {
  const today = todayISO()
  if (iso === today) return 'Today'
  if (iso === addDays(today, -1)) return 'Yesterday'
  return formatDate(iso, { weekday: 'short', day: 'numeric', month: 'short' })
}

/** @param {number} seconds */
export function formatGap(seconds) {
  const gap = Math.round(Math.abs(seconds))
  return gap < 60 ? `${gap} sec apart` : `${Math.round(gap / 60)} min apart`
}

/** Accepts "MM:SS" or "HH:MM:SS"; returns 0 when invalid. @param {string} value */
export function timeToSeconds(value) {
  const parts = String(value || '').trim().split(':')
  if (parts.length < 2 || parts.length > 3 || parts.some(p => p === '' || Number.isNaN(Number(p)))) return 0
  const nums = parts.map(Number)
  if (nums.some(n => n < 0) || nums.slice(1).some(n => n >= 60)) return 0
  return nums.length === 3 ? nums[0] * 3600 + nums[1] * 60 + nums[2] : nums[0] * 60 + nums[1]
}

/** "TEMPO" / "AEROBIC_BASE" → "Tempo" / "Aerobic base". @param {string|null|undefined} label */
export function humanizeLabel(label) {
  if (!label) return ''
  const text = label.toLowerCase().replace(/_/g, ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}

/** @param {string|null|undefined} isoTimestamp */
export function formatTimeAgo(isoTimestamp) {
  if (!isoTimestamp) return 'never'
  const diff = Date.now() - new Date(isoTimestamp).getTime()
  if (!Number.isFinite(diff)) return 'unknown'
  const minutes = Math.round(diff / 60000)
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  return `${Math.round(hours / 24)}d ago`
}
