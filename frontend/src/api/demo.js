// @ts-check
// Static demo build (`npm run build:demo`, i.e. vite --mode demo, or VITE_STATIC_DEMO=1): no backend. GET requests are served from JSON
// snapshots of the synthetic athlete recorded by backend/scripts/record_demo.py; every write is refused politely.

export const STATIC_DEMO = import.meta.env.MODE === 'demo' || import.meta.env.VITE_STATIC_DEMO === '1'
export const INSTALL_URL = 'https://gitlab.com/nuthi.bng43/garmin_dashboard#install'
export const DEMO_NOTICE = 'This is a demo with made-up data — install Signal to use your own.'
/** Fired on window when the demo refuses an action, so the banner can draw attention to itself. */
export const DEMO_BLOCKED_EVENT = 'signal:demo-blocked'

/** Snapshot file name for a request. Must match key() in backend/scripts/record_demo.py. */
export function demoKey(path, params = {}) {
  const name = path.replace(/^\/api\//, '').replaceAll('/', '__')
  const query = new URLSearchParams(
    Object.entries(params).filter(([k, v]) => k !== 'mode' && v != null && v !== '').map(([k, v]) => [k, String(v)]).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)),
  ).toString()
  return (query ? `${name}_${query}` : name).replace(/[^A-Za-z0-9_.-]/g, '-')
}

const url = key => `${import.meta.env.BASE_URL}demo-data/${key}.json`

/** The snapshot for this exact request, else the same path without parameters, else null. */
export async function demoGet(path, params, signal) {
  for (const key of new Set([demoKey(path, params), demoKey(path)])) {
    const response = await fetch(url(key), { signal })
    if (response.ok && (response.headers.get('content-type') ?? '').includes('json')) return response.json()
  }
  return null
}

export function demoBlocked() {
  window.dispatchEvent(new Event(DEMO_BLOCKED_EVENT))
}
