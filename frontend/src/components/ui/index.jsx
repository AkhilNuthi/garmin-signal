import { Component, useEffect, useId, useRef, useState } from 'react'
import { AlertTriangle, CircleHelp, FlaskConical, X } from 'lucide-react'
import { clamp01 } from '../../lib/scales.js'
import styles from './ui.module.css'

const cx = (...names) => names.filter(Boolean).join(' ')

export function Card({ as: Tag = 'section', className, flush, children, ...rest }) {
  return <Tag className={cx(styles.card, flush && styles.cardFlush, className)} {...rest}>{children}</Tag>
}

export function CardHeader({ kicker, title, actions, id }) {
  return (
    <div className={styles.cardHeader}>
      <div>
        {kicker && <div className={styles.kicker}>{kicker}</div>}
        {title && <h2 className={styles.cardTitle} id={id}>{title}</h2>}
      </div>
      {actions && <div className={styles.cardActions}>{actions}</div>}
    </div>
  )
}

export function Kicker({ children }) {
  return <div className={styles.kicker}>{children}</div>
}

export function Stat({ label, value, unit, hint, small, className }) {
  return (
    <div className={cx(styles.stat, small && styles.statSmall, className)}>
      <span className={styles.statLabel}>{label}</span>
      <span className={styles.statValue}>{value}{unit && <small>{unit}</small>}</span>
      {hint && <span className={styles.statHint}>{hint}</span>}
    </div>
  )
}

/** Circular progress. `value` is 0..1; overflow past 1 is clamped visually. */
export function Ring({ value, size = 120, stroke = 10, color = 'var(--accent-strong)', label, children }) {
  const radius = (size - stroke) / 2
  const circumference = 2 * Math.PI * radius
  const [shown, setShown] = useState(0)
  useEffect(() => {
    const frame = requestAnimationFrame(() => setShown(clamp01(value || 0)))
    return () => cancelAnimationFrame(frame)
  }, [value])
  return (
    <div className={styles.ring} style={{ width: size, height: size }} role="img" aria-label={label}>
      <svg width={size} height={size} aria-hidden="true">
        <circle className={styles.ringTrack} cx={size / 2} cy={size / 2} r={radius} fill="none" strokeWidth={stroke} />
        <circle className={styles.ringValue} cx={size / 2} cy={size / 2} r={radius} fill="none" stroke={color} strokeWidth={stroke}
          strokeLinecap="round" strokeDasharray={circumference} strokeDashoffset={circumference * (1 - shown)} />
      </svg>
      <div className={styles.ringCenter}>{children}</div>
    </div>
  )
}

export function ProgressBar({ value, color, height = 8, label, className }) {
  return (
    <div className={cx(styles.bar, className)} style={{ height }} role="progressbar" aria-label={label}
      aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(clamp01(value || 0) * 100)}>
      <span className={styles.barFill} style={{ width: `${clamp01(value || 0) * 100}%`, background: color }} />
    </div>
  )
}

export function Segmented({ options, value, onChange, label }) {
  return (
    <div className={styles.segmented} role="group" aria-label={label}>
      {options.map(option => {
        const [key, text] = Array.isArray(option) ? option : [option, option]
        return (
          <button key={key} type="button" className={styles.segment} aria-pressed={value === key} onClick={() => onChange(key)}>
            {text}
          </button>
        )
      })}
    </div>
  )
}

export function Button({ variant, size, icon: Icon, children, className, iconOnly, type = 'button', ...rest }) {
  return (
    <button type={type} className={cx(styles.button, variant && styles[variant], size === 'small' && styles.small, iconOnly && styles.iconButton, className)} {...rest}>
      {Icon && <Icon size={size === 'small' ? 14 : 15} aria-hidden="true" />}
      {children}
    </button>
  )
}

const PILL_TONES = { accent: styles.pillAccent, good: styles.pillGood, warn: styles.pillWarn, bad: styles.pillBad }

export function Pill({ tone, dot, children, title }) {
  return (
    <span className={cx(styles.pill, PILL_TONES[tone])} title={title}>
      {dot && <i className={styles.pillDot} style={{ background: dot }} aria-hidden="true" />}
      {children}
    </span>
  )
}

export function EmptyState({ icon: Icon, title, children, action }) {
  return (
    <div className={styles.empty}>
      {Icon && <div className={styles.emptyIcon}><Icon size={20} /></div>}
      <b>{title}</b>
      {children && <span>{children}</span>}
      {action}
    </div>
  )
}

export function ErrorState({ error, onRetry }) {
  return (
    <div className={styles.error} role="alert">
      <AlertTriangle size={16} />
      <div>
        {error?.message || 'Something went wrong.'}
        {error?.requestId && <span className={styles.errorMeta}>Request ID {error.requestId}</span>}
      </div>
      {onRetry && <Button size="small" variant="ghost" onClick={onRetry}>Retry</Button>}
    </div>
  )
}

export function Skeleton({ height = 120, width = '100%', className }) {
  return <div className={cx(styles.skeleton, className)} style={{ height, width }} aria-hidden="true" />
}

/** Renders loading / error / ready states for a React Query result. */
export function QueryState({ query, skeleton = 160, children }) {
  if (query.isPending) return <Skeleton height={skeleton} />
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />
  return children(query.data)
}

export function Drawer({ title, kicker, onClose, children }) {
  const panel = useRef(null)
  const titleId = useId()
  // Keep the latest onClose without re-running the mount effect (callers pass inline functions,
  // and re-running would steal focus from inputs whenever the parent re-renders).
  const closeRef = useRef(onClose)
  useEffect(() => {
    closeRef.current = onClose
  })
  useEffect(() => {
    const previous = document.activeElement
    panel.current?.focus()
    const onKey = event => event.key === 'Escape' && closeRef.current()
    document.addEventListener('keydown', onKey)
    const { overflow } = document.body.style
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.style.overflow = overflow
      previous?.focus?.()
    }
  }, [])
  return (
    <div className={styles.scrim} onMouseDown={event => event.target === event.currentTarget && onClose()}>
      <aside className={styles.drawer} role="dialog" aria-modal="true" aria-labelledby={titleId} ref={panel} tabIndex={-1}>
        <div className={styles.drawerHead}>
          <div>
            {kicker && <div className={styles.kicker}>{kicker}</div>}
            <h2 className={styles.drawerTitle} id={titleId}>{title}</h2>
          </div>
          <Button iconOnly variant="ghost" icon={X} onClick={onClose} aria-label="Close" />
        </div>
        {children}
      </aside>
    </div>
  )
}

export function InfoTip({ children, label = 'More information' }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  return (
    <span className={styles.tip} onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button type="button" className={styles.tipButton} aria-label={label} aria-expanded={open} aria-describedby={open ? id : undefined}
        onClick={() => setOpen(o => !o)} onBlur={() => setOpen(false)}>
        <CircleHelp size={15} />
      </button>
      {open && <span role="tooltip" id={id} className={styles.tipBubble}>{children}</span>}
    </span>
  )
}

const GRADE_COLOR = { A: 'var(--status-good)', B: 'var(--series-1)', H: 'var(--status-warning)' }

/** "Method" chip: how a number is calculated, how strong the evidence is and what it cites. */
export function MethodChip({ method }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  if (!method) return null
  return (
    <span className={styles.tip} onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button type="button" className={styles.methodChip} aria-label={`How this is calculated (${method.grade_label})`} aria-expanded={open}
        aria-describedby={open ? id : undefined} onClick={() => setOpen(o => !o)} onBlur={() => setOpen(false)}>
        <FlaskConical size={12} aria-hidden="true" /> Method
      </button>
      {open && (
        <span role="tooltip" id={id} className={cx(styles.tipBubble, styles.methodBubble)}>
          <span className={styles.methodGrade}><i style={{ background: GRADE_COLOR[method.grade] }} />{method.grade_label} · v{method.version}</span>
          <span>{method.summary}</span>
          <span className={styles.methodRefs}>{method.refs.map(ref => <span key={ref}>{ref}</span>)}</span>
        </span>
      )}
    </span>
  )
}

export function Field({ label, children }) {
  return <label className={styles.field}>{label}{children}</label>
}

export const inputClass = styles.input

export class ErrorBoundary extends Component {
  state = { error: null }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('Page crashed', error, info.componentStack)
  }

  render() {
    if (this.state.error) {
      return (
        <ErrorState error={{ message: 'This page hit an unexpected error. Try reloading; your data is safe.' }}
          onRetry={() => this.setState({ error: null })} />
      )
    }
    return this.props.children
  }
}
