// @ts-check
// localStorage can throw (private mode, blocked storage); preferences are conveniences only.

/** @param {string} key @param {string|null} [fallback] */
export function readPref(key, fallback = null) {
  try {
    return window.localStorage.getItem(key) ?? fallback
  } catch {
    return fallback
  }
}

/** @param {string} key @param {string|null} value */
export function writePref(key, value) {
  try {
    if (value == null) window.localStorage.removeItem(key)
    else window.localStorage.setItem(key, value)
  } catch {
    /* ignore */
  }
}
