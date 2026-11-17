import { useState } from 'react'
import { Check, Plus, Trash2 } from 'lucide-react'
import { useDeleteJournal, useSaveJournal } from '../../api/hooks.js'
import { useMode } from '../../app/providers/ModeProvider.jsx'
import { useToast } from '../../app/providers/ToastProvider.jsx'
import { Button, inputClass } from '../../components/ui/index.jsx'
import { ENERGY, MOODS, PRESET_TAGS } from './journalMeta.js'
import styles from './journal.module.css'

const MAX_TAGS = 8

export function EntryForm({ day, entry }) {
  const { isDemo } = useMode()
  const { notify } = useToast()
  const save = useSaveJournal()
  const remove = useDeleteJournal()
  const [mood, setMood] = useState(entry?.mood ?? null)
  const [energy, setEnergy] = useState(entry?.energy ?? null)
  const [note, setNote] = useState(entry?.note ?? '')
  const [tags, setTags] = useState(entry?.tags ?? [])
  const [custom, setCustom] = useState('')
  const dirty = mood !== (entry?.mood ?? null) || energy !== (entry?.energy ?? null) || note !== (entry?.note ?? '')
    || tags.join('|') !== (entry?.tags ?? []).join('|')

  const toggleTag = tag => setTags(current => (current.includes(tag) ? current.filter(t => t !== tag) : current.length < MAX_TAGS ? [...current, tag] : current))
  const addCustom = () => {
    const tag = custom.trim().toLowerCase().slice(0, 24)
    if (tag && !tags.includes(tag)) toggleTag(tag)
    setCustom('')
  }

  const submit = event => {
    event?.preventDefault()
    if (isDemo) return
    save.mutate({ day, entry: { mood, energy, note, tags } }, {
      onSuccess: () => notify('Journal saved'),
      onError: error => notify(error.message, 'error'),
    })
  }

  const destroy = () => remove.mutate(day, {
    onSuccess: () => {
      setMood(null); setEnergy(null); setNote(''); setTags([])
      notify('Entry deleted')
    },
    onError: error => notify(error.message, 'error'),
  })

  return (
    <form className={styles.entry} onSubmit={submit} onKeyDown={e => (e.ctrlKey || e.metaKey) && e.key === 'Enter' && submit(e)}>
      <Scale label="Mood" options={MOODS} value={mood} onChange={setMood} disabled={isDemo} />
      <Scale label="Energy" options={ENERGY} value={energy} onChange={setEnergy} disabled={isDemo} />
      <fieldset className={styles.fieldset} disabled={isDemo}>
        <legend>Tags</legend>
        <div className={styles.tags}>
          {[...new Set([...PRESET_TAGS, ...tags])].map(tag => (
            <button type="button" key={tag} className={styles.tag} aria-pressed={tags.includes(tag)} onClick={() => toggleTag(tag)}>{tag}</button>
          ))}
          <span className={styles.customTag}>
            <input value={custom} maxLength={24} placeholder="add tag" aria-label="Custom tag" onChange={e => setCustom(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && (e.preventDefault(), addCustom())} />
            <button type="button" onClick={addCustom} aria-label="Add tag"><Plus size={13} /></button>
          </span>
        </div>
      </fieldset>
      <label className={styles.noteLabel}>
        <span>Notes</span>
        <textarea className={`${inputClass} ${styles.ruled}`} value={note} maxLength={2000} rows={5} disabled={isDemo}
          placeholder="How did today feel? What did you learn?" onChange={e => setNote(e.target.value)} />
      </label>
      {isDemo ? (
        <p className={styles.demoNote}>The demo journal is read-only — switch to My data to write your own.</p>
      ) : (
        <div className={styles.entryActions}>
          <Button type="submit" variant="primary" icon={Check} disabled={!dirty || save.isPending}>{save.isPending ? 'Saving…' : 'Save entry'}</Button>
          {entry && <Button variant="ghost" className={styles.danger} icon={Trash2} onClick={destroy} disabled={remove.isPending}>Delete</Button>}
          <span className={styles.hint}>Ctrl + Enter to save</span>
        </div>
      )}
    </form>
  )
}

function Scale({ label, options, value, onChange, disabled }) {
  return (
    <fieldset className={styles.fieldset} disabled={disabled}>
      <legend>{label}</legend>
      <div className={styles.scale} role="radiogroup" aria-label={label}>
        {options.map(option => (
          <button type="button" key={option.value} role="radio" aria-checked={value === option.value}
            className={styles.scaleOption} onClick={() => onChange(value === option.value ? null : option.value)} title={option.label}>
            <option.icon size={20} aria-hidden="true" />
            <span>{option.label}</span>
          </button>
        ))}
      </div>
    </fieldset>
  )
}
