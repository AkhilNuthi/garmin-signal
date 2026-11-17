import { useState } from 'react'

/**
 * SVG donut with a surface-coloured gap between slices and slice hover.
 * @param {{ data: { key: string, label: string, value: number, color: string }[], size?: number, thickness?: number,
 *           ariaLabel: string, children?: React.ReactNode, onHover?: (key: string|null) => void }} props
 */
export function Donut({ data, size = 156, thickness = 18, ariaLabel, children, onHover }) {
  const [active, setActive] = useState(null)
  const total = data.reduce((sum, d) => sum + d.value, 0)
  const r = (size - thickness) / 2
  const c = size / 2
  let angle = -Math.PI / 2
  const gap = data.length > 1 ? 0.035 : 0

  const hover = key => {
    setActive(key)
    onHover?.(key)
  }

  return (
    <div style={{ position: 'relative', width: size, height: size, flex: 'none' }}>
      <svg width={size} height={size} role="img" aria-label={ariaLabel}>
        <circle cx={c} cy={c} r={r} fill="none" stroke="var(--surface-sunken)" strokeWidth={thickness} />
        {total > 0 && data.map(d => {
          const sweep = (d.value / total) * Math.PI * 2
          const start = angle + gap / 2
          const end = angle + sweep - gap / 2
          angle += sweep
          if (end <= start) return null
          const large = end - start > Math.PI ? 1 : 0
          const path = `M${c + r * Math.cos(start)},${c + r * Math.sin(start)}A${r},${r} 0 ${large} 1 ${c + r * Math.cos(end)},${c + r * Math.sin(end)}`
          return (
            <path key={d.key} d={sweep >= Math.PI * 2 - 0.001 ? circlePath(c, r) : path} fill="none" stroke={d.color}
              strokeWidth={active === d.key ? thickness + 4 : thickness} opacity={active && active !== d.key ? 0.4 : 1}
              style={{ transition: 'opacity 120ms, stroke-width 120ms', cursor: 'pointer' }}
              onMouseEnter={() => hover(d.key)} onMouseLeave={() => hover(null)}>
              <title>{`${d.label}: ${Math.round((d.value / total) * 100)}%`}</title>
            </path>
          )
        })}
      </svg>
      <div style={{ position: 'absolute', inset: 0, display: 'grid', placeContent: 'center', textAlign: 'center', pointerEvents: 'none' }}>
        {children}
      </div>
    </div>
  )
}

const circlePath = (c, r) => `M${c - r},${c}a${r},${r} 0 1 0 ${2 * r},0a${r},${r} 0 1 0 ${-2 * r},0`
