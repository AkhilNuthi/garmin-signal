import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { readPref, writePref } from '../../lib/storage.js'

const STORAGE_KEY = 'signal.theme'
const ThemeContext = createContext(null)
const media = () => window.matchMedia?.('(prefers-color-scheme: dark)')

function resolve(preference) {
  if (preference === 'light' || preference === 'dark') return preference
  return media()?.matches ? 'dark' : 'light'
}

/** preference: 'light' | 'dark' | 'system'. The pre-paint script in index.html applies it before React loads. */
export function ThemeProvider({ children }) {
  const [preference, setPreference] = useState(() => readPref(STORAGE_KEY, 'system'))
  const [resolved, setResolved] = useState(() => resolve(preference))

  useEffect(() => {
    const apply = () => {
      const theme = resolve(preference)
      setResolved(theme)
      // Always stamp the resolved theme so CSS needs a single dark-mode selector.
      const root = document.documentElement
      root.dataset.theme = theme
      root.style.colorScheme = theme
      document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'dark' ? '#0f1311' : '#f3f4ef')
    }
    apply()
    const query = media()
    query?.addEventListener?.('change', apply)
    return () => query?.removeEventListener?.('change', apply)
  }, [preference])

  const choose = useCallback(next => {
    setPreference(next)
    writePref(STORAGE_KEY, next === 'system' ? null : next)
  }, [])

  const value = useMemo(() => ({ preference, resolved, setPreference: choose }), [preference, resolved, choose])
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}

export function useTheme() {
  const context = useContext(ThemeContext)
  if (!context) throw new Error('useTheme must be used inside ThemeProvider')
  return context
}
