import { Route } from 'lucide-react'
import { useSavePreferences } from '../../api/hooks.js'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { Card, CardHeader } from '../../components/ui/index.jsx'
import page from '../page.module.css'

/** GPS route download for Explorer; on by default because tracks never leave the local database. */
export function TracksCard({ settings }) {
  const save = useSavePreferences()
  const { notify } = useToast()
  const toggle = event => save.mutate({ tracks_enabled: event.target.checked }, {
    onSuccess: r => notify(r.tracks_enabled ? 'GPS routes on. Up to 20 arrive with each sync.' : 'GPS routes off'),
    onError: e => notify(e.message, 'error'),
  })
  return (
    <Card id="tracks">
      <CardHeader kicker="Explorer" title="GPS routes" actions={<Route size={16} />} />
      <div className={page.stackLg}>
        <label className={page.row}>
          <input type="checkbox" checked={Boolean(settings.tracks_enabled)} onChange={toggle} disabled={save.isPending} />
          <span>Download the route of each outdoor activity</span>
        </label>
        <p className={page.small}>
          Each sync fetches up to 20 routes from Garmin, newest first. Routes are simplified and kept in the local
          database only. They are never included in the ML export or sent to any other service. Backups include them.
        </p>
      </div>
    </Card>
  )
}
