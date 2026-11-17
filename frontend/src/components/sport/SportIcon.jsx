import { sportMeta } from './sportMeta.js'

export function SportIcon({ sport, size = 15, className = '', withColor = true }) {
  const { icon: Icon, color } = sportMeta(sport)
  return <Icon size={size} className={className} style={withColor ? { color } : undefined} aria-hidden="true" />
}

export function SportDot({ sport, size = 8 }) {
  return <i aria-hidden="true" style={{ display: 'inline-block', width: size, height: size, borderRadius: 3, background: sportMeta(sport).color, flex: 'none' }} />
}
