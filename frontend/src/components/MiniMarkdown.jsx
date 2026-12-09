import { Fragment } from 'react'

// **bold**, *italic*, `code` and [text](https://…). Underscores are left alone: tool and metric names contain them.
const INLINE = /(\*\*[^*\n]+\*\*|`[^`\n]+`|\[[^\]\n]+\]\(https?:\/\/[^)\s]+\)|\*[^*\s][^*\n]*\*)/g

/** Inline markup as React elements. Everything is rendered as text, never as HTML. */
function inline(text) {
  return text.split(INLINE).map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) return <strong key={i}>{part.slice(2, -2)}</strong>
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) return <code key={i}>{part.slice(1, -1)}</code>
    const link = part.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/)
    if (link) return <a key={i} href={link[2]} target="_blank" rel="noopener noreferrer">{link[1]}</a>
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) return <em key={i}>{part.slice(1, -1)}</em>
    return <Fragment key={i}>{part}</Fragment>
  })
}

/**
 * The small subset of markdown that model answers and weekly reports use: ### headings, "- " and "1. " lists,
 * **bold**, *italic*, `code`, http(s) links and paragraphs. Deliberately tiny: no HTML, no images, no other link schemes.
 * @param {{ text: string, className?: string }} props
 */
export function MiniMarkdown({ text, className }) {
  const blocks = []
  let list = null
  for (const raw of (text || '').split('\n')) {
    const line = raw.trimEnd()
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/)
    const numbered = !bullet && line.match(/^\s*\d{1,2}[.)]\s+(.*)$/)
    if (bullet || numbered) {
      const type = bullet ? 'ul' : 'ol'
      if (!list || list.type !== type) blocks.push(list = { type, items: [] })
      list.items.push((bullet || numbered)[1])
      continue
    }
    list = null
    if (!line.trim()) continue
    const heading = line.match(/^#{1,6}\s+(.*)$/)
    blocks.push(heading ? { type: 'h', text: heading[1] } : { type: 'p', text: line })
  }
  return (
    <div className={className}>
      {blocks.map((b, i) => {
        if (b.type === 'ul') return <ul key={i}>{b.items.map((item, j) => <li key={j}>{inline(item)}</li>)}</ul>
        if (b.type === 'ol') return <ol key={i}>{b.items.map((item, j) => <li key={j}>{inline(item)}</li>)}</ol>
        return b.type === 'h' ? <h4 key={i}>{inline(b.text)}</h4> : <p key={i}>{inline(b.text)}</p>
      })}
    </div>
  )
}
