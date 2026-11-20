// @ts-check

/** Fired on window when any request is refused for lack of a session (see AuthGate). */
export const AUTH_REQUIRED_EVENT = 'signal:auth-required'

export class ApiError extends Error {
  /** @param {string} message @param {number} status @param {string|null} requestId */
  constructor(message, status, requestId) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.requestId = requestId
  }
}

/** FastAPI validation errors arrive as a list; turn them into one readable sentence. */
function detailMessage(detail) {
  if (!detail) return 'Something went wrong.'
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map(d => d.msg ?? String(d)).join(' · ')
  return String(detail)
}

/**
 * JSON request against the local API. A Blob/File body is sent as-is (e.g. a backup to restore).
 * @param {string} path
 * @param {{ method?: string, body?: unknown, signal?: AbortSignal, params?: Record<string, string|number|null|undefined> }} [options]
 */
export async function request(path, { method = 'GET', body, signal, params } = {}) {
  const query = params
    ? new URLSearchParams(Object.entries(params).filter(([, v]) => v != null && v !== '').map(([k, v]) => [k, String(v)])).toString()
    : ''
  const raw = body instanceof Blob
  const response = await fetch(query ? `${path}?${query}` : path, {
    method,
    signal,
    headers: body !== undefined ? { 'Content-Type': raw ? 'application/octet-stream' : 'application/json' } : undefined,
    body: body !== undefined && !raw ? JSON.stringify(body) : body,
  })
  if (response.status === 204) return null
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) {
    // A password is set and this browser isn't signed in (or its session ended): show the lock screen.
    if (response.status === 401 && !path.startsWith('/api/auth/')) window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT))
    throw new ApiError(detailMessage(payload.detail), response.status, response.headers.get('X-Request-ID'))
  }
  return payload
}
