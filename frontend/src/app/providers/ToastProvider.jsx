import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { Check, Info, X } from 'lucide-react'
import styles from './Toast.module.css'

const ToastContext = createContext(null)
const DURATION_MS = 4000

export function ToastProvider({ children }) {
  const [toast, setToast] = useState(null)

  const notify = useCallback((message, tone = 'success') => setToast({ message, tone, id: Date.now() }), [])

  useEffect(() => {
    if (!toast) return undefined
    const timer = setTimeout(() => setToast(null), DURATION_MS)
    return () => clearTimeout(timer)
  }, [toast])

  const value = useMemo(() => ({ notify }), [notify])
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className={styles.region} role="status" aria-live="polite">
        {toast && (
          <div key={toast.id} className={`${styles.toast} ${styles[toast.tone] ?? ''}`}>
            <span className={styles.icon}>{toast.tone === 'error' ? <Info size={14} /> : <Check size={14} />}</span>
            <span>{toast.message}</span>
            <button type="button" onClick={() => setToast(null)} aria-label="Dismiss"><X size={14} /></button>
          </div>
        )}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast() {
  const context = useContext(ToastContext)
  if (!context) throw new Error('useToast must be used inside ToastProvider')
  return context
}
