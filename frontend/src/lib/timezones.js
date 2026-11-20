// @ts-check

/** The browser's IANA timezone (e.g. "Asia/Kolkata"), or "" when unknown. */
export function browserTimezone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone ?? ''
  } catch {
    return ''
  }
}

/** Every IANA zone the browser knows, always including `current`. */
export function timezoneOptions(current = '') {
  let zones = []
  try {
    zones = Intl.supportedValuesOf('timeZone')
  } catch {
    /* older browsers: offer the current zone only */
  }
  return current && !zones.includes(current) ? [current, ...zones] : zones
}
