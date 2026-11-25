import { Fragment } from 'react'

/** Inline **bold** only. Everything is rendered as text, never as HTML. */
function inline(text) {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') ? <strong key={i}>{part.slice(2, -2)}</strong> : <Fragment key={i}>{part}</Fragment>)
}

/**
 * The small subset of markdown that model answers and weekly reports use: ### headings, "- " bullets,
 * **bold** and paragraphs. Deliberately tiny: no links, no HTML.
 * @param {{ text: string, className?: string }} props
 */
export function MiniMarkdown({ text, className }) {
  const blocks = []
  let list = null
  for (const raw of (text || '').split('\n')) {
    const line = raw.trimEnd()
    const bullet = line.match(/^\s*[-*•]\s+(.*)$/)
    if (bullet) {
      if (!list) blocks.push(list = { type: 'ul', items: [] })
      list.items.push(bullet[1])
      continue
    }
    list = null
    if (!line.trim()) continue
    const heading = line.match(/^#{1,6}\s+(.*)$/)
    blocks.push(heading ? { type: 'h', text: heading[1] } : { type: 'p', text: line })
  }
  return (
    <div className={className}>
      {blocks.map((b, i) => b.type === 'ul'
        ? <ul key={i}>{b.items.map((item, j) => <li key={j}>{inline(item)}</li>)}</ul>
        : b.type === 'h' ? <h4 key={i}>{inline(b.text)}</h4> : <p key={i}>{inline(b.text)}</p>)}
    </div>
  )
}
