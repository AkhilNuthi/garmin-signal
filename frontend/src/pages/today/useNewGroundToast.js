import { useEffect } from 'react'
import { useMode } from '../../app/providers/ModeProvider.jsx'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { readPref, writePref } from '../../lib/storage.js'

/** Once per activity: "+7 new tiles on Morning run". */
export function useNewGroundToast(latest) {
  const { mode } = useMode()
  const { notify } = useToast()
  useEffect(() => {
    if (!latest) return
    const key = `signal.explorer.toast.${mode}`
    if (readPref(key) === latest.activity_id) return
    writePref(key, latest.activity_id)
    notify(`+${latest.new_tiles} new tile${latest.new_tiles === 1 ? '' : 's'} on ${latest.name ?? 'your latest activity'}. See them on the Explorer map.`)
  }, [latest, mode, notify])
}
