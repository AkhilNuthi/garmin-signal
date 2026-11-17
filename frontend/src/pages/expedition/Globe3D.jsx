import { useId } from 'react'

/**
 * Stylised globe with an orbit ring that fills with progress and a walker dot at the front.
 * Pure SVG + CSS (the slow spin is disabled under prefers-reduced-motion).
 */
export function Globe3D({ progress, size = 230 }) {
  const id = useId().replace(/:/g, '')
  const c = size / 2
  const r = size * 0.3
  const rx = size * 0.46
  const ry = size * 0.13
  const fraction = Math.max(0, Math.min(1, progress))
  // Walker position on the orbit ellipse, starting at the front (bottom) and moving right.
  const angle = Math.PI / 2 - fraction * Math.PI * 2
  const dot = { x: c + rx * Math.cos(angle), y: c + ry * Math.sin(angle) }
  const orbit = `M ${c} ${c + ry} A ${rx} ${ry} 0 1 0 ${c} ${c - ry} A ${rx} ${ry} 0 1 0 ${c} ${c + ry}`

  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`Globe, ${(fraction * 100).toFixed(1)}% of a lap walked`} style={{ flex: 'none', overflow: 'visible' }}>
      <defs>
        <radialGradient id={`${id}-ocean`} cx="35%" cy="30%" r="75%">
          <stop offset="0%" stopColor="#5aa7ff" />
          <stop offset="55%" stopColor="#1f5fbf" />
          <stop offset="100%" stopColor="#0b2259" />
        </radialGradient>
        <radialGradient id={`${id}-glow`} cx="50%" cy="50%" r="50%">
          <stop offset="60%" stopColor="#5aa7ff" stopOpacity="0.35" />
          <stop offset="100%" stopColor="#5aa7ff" stopOpacity="0" />
        </radialGradient>
        <clipPath id={`${id}-clip`}><circle cx={c} cy={c} r={r} /></clipPath>
      </defs>
      {/* back half of the orbit */}
      <path d={orbit} fill="none" stroke="rgba(255,255,255,0.14)" strokeWidth="1.5" />
      <circle cx={c} cy={c} r={r * 1.35} fill={`url(#${id}-glow)`} />
      <circle cx={c} cy={c} r={r} fill={`url(#${id}-ocean)`} />
      <g clipPath={`url(#${id}-clip)`} className="globe-spin">
        <g fill="#7ee0a4" opacity="0.85">
          <path d={`M${c - r * 0.6},${c - r * 0.35} q${r * 0.25},${-r * 0.3} ${r * 0.5},${-r * 0.12} t${r * 0.15},${r * 0.4} q${-r * 0.3},${r * 0.2} ${-r * 0.55},${r * 0.05}z`} />
          <path d={`M${c + r * 0.05},${c - r * 0.1} q${r * 0.35},${-r * 0.15} ${r * 0.55},${r * 0.1} q${-r * 0.05},${r * 0.45} ${-r * 0.3},${r * 0.6} q${-r * 0.2},${-r * 0.3} ${-r * 0.25},${-r * 0.7}z`} />
          <path d={`M${c - r * 0.45},${c + r * 0.3} q${r * 0.2},${-r * 0.05} ${r * 0.3},${r * 0.2} q${-r * 0.1},${r * 0.3} ${-r * 0.25},${r * 0.25}z`} />
        </g>
        {[-0.5, 0, 0.5].map(k => (
          <ellipse key={k} cx={c} cy={c + k * r} rx={r * Math.sqrt(1 - k * k)} ry={r * 0.12} fill="none" stroke="rgba(255,255,255,0.18)" />
        ))}
        {[0.35, 0.7].map(k => <ellipse key={k} cx={c} cy={c} rx={r * k} ry={r} fill="none" stroke="rgba(255,255,255,0.14)" />)}
      </g>
      <circle cx={c} cy={c} r={r} fill="none" stroke="rgba(255,255,255,0.25)" />
      {/* progress along the orbit (front portion drawn over the globe) */}
      <path d={orbit} fill="none" stroke="#d4fa45" strokeWidth="3" strokeLinecap="round" pathLength="100"
        strokeDasharray={`${fraction * 100} 100`} style={{ filter: 'drop-shadow(0 0 6px rgba(212,250,69,0.7))' }} />
      <circle cx={dot.x} cy={dot.y} r="6.5" fill="#d4fa45" stroke="#0d1233" strokeWidth="2.5" />
      <circle cx={dot.x} cy={dot.y} r="11" fill="none" stroke="#d4fa45" opacity="0.5" className="globe-pulse" />
    </svg>
  )
}
