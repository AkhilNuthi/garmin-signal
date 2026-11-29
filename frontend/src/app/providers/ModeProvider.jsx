import { createContext, useCallback, useContext, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { request } from '../../api/client.js'
import { readPref, writePref } from '../../lib/storage.js'
import { STATIC_DEMO, demoBlocked } from '../../api/demo.js'

const STORAGE_KEY = 'signal.mode'
const ModeContext = createContext(null)

function storedMode() {
  const value = readPref(STORAGE_KEY)
  return value === 'live' || value === 'demo' ? value : null
}

/**
 * Data mode: 'demo' (synthetic athlete) or 'live' (locally synced Garmin data).
 * An explicit choice is remembered; otherwise live is used when a Garmin key is
 * configured and synced data exists.
 */
export function ModeProvider({ children }) {
  const [chosen, setChosen] = useState(() => (STATIC_DEMO ? 'demo' : storedMode()))
  const settings = useQuery({
    queryKey: ['settings'],
    queryFn: ({ signal }) => request('/api/settings', { signal }),
    enabled: chosen === null,
  })

  let derived = null
  if (settings.data) derived = settings.data.live_configured && settings.data.data_range?.last ? 'live' : 'demo'
  else if (settings.isError) derived = 'demo'
  const mode = chosen ?? derived

  const setMode = useCallback(next => {
    if (STATIC_DEMO && next !== 'demo') return demoBlocked()
    setChosen(next)
    writePref(STORAGE_KEY, next)
  }, [])

  const value = useMemo(() => ({ mode: mode ?? 'demo', ready: mode !== null, isDemo: mode !== 'live', explicit: chosen !== null, setMode }), [mode, chosen, setMode])
  return <ModeContext.Provider value={value}>{children}</ModeContext.Provider>
}

export function useMode() {
  const context = useContext(ModeContext)
  if (!context) throw new Error('useMode must be used inside ModeProvider')
  return context
}
