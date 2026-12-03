import type { ReactNode } from 'react'

/**
 * Minimal Markdown renderer for AI answers: headings, bold, italic, inline code,
 * code blocks, bullet and numbered lists, paragraphs, and clickable [S1] source
 * markers. No dependency and no raw HTML: everything is built as React elements,
 * so text from the model can never inject markup. Links are not rendered.
 */

interface Props {
  text: string
  /** Called for each valid citation marker; return null to leave the marker as plain text. */
  renderCitation: (id: string, key: string) => ReactNode | null
}

type Block =
  | { kind: 'heading'; level: number; text: string }
  | { kind: 'code'; text: string }
  | { kind: 'list'; ordered: boolean; items: string[] }
  | { kind: 'paragraph'; text: string }

const FENCE = /^\s*```/
const HEADING = /^\s{0,3}(#{1,6})\s+(.*)$/
const BULLET = /^\s*[-*+]\s+(.*)$/
const NUMBERED = /^\s*\d+[.)]\s+(.*)$/
// The model sometimes escapes Markdown punctuation (\*\*bold\*\*, \- item).
const ESCAPED = /\\([*_`#\-+.()[\]>!~|])/g

/** Removes backslashes the model put in front of Markdown punctuation. */
function unescape(s: string): string {
  return s.replace(ESCAPED, '$1')
}

function parseBlocks(raw: string): Block[] {
  const lines = raw.replace(/\r\n?/g, '\n').split('\n')
  const blocks: Block[] = []
  let para: string[] = []
  let i = 0

  const flush = () => {
    if (para.length) blocks.push({ kind: 'paragraph', text: para.join('\n') })
    para = []
  }

  while (i < lines.length) {
    const line = lines[i]
    if (FENCE.test(line)) {
      flush()
      const code: string[] = []
      i++
      while (i < lines.length && !FENCE.test(lines[i])) code.push(lines[i++])
      i++ // closing fence (or end of text for an unterminated block)
      blocks.push({ kind: 'code', text: code.join('\n') })
      continue
    }
    const text = unescape(line)
    const heading = HEADING.exec(text)
    const bullet = BULLET.exec(text)
    const numbered = NUMBERED.exec(text)
    if (heading) {
      flush()
      blocks.push({ kind: 'heading', level: heading[1].length, text: heading[2] })
    } else if (bullet || numbered) {
      flush()
      const ordered = !bullet
      const last = blocks[blocks.length - 1]
      const item = (bullet ?? numbered)![1]
      if (last?.kind === 'list' && last.ordered === ordered) last.items.push(item)
      else blocks.push({ kind: 'list', ordered, items: [item] })
    } else if (text.trim() === '') {
      flush()
    } else {
      para.push(text)
    }
    i++
  }
  flush()

  // Drop a block that exactly repeats the one before it (a model repeating itself).
  return blocks.filter((b, n) => n === 0 || JSON.stringify(b) !== JSON.stringify(blocks[n - 1]))
}

// code span | **bold** | [S1] | *italic* (not touching spaces)
const INLINE = /(`[^`\n]+`)|(\*\*(.+?)\*\*)|(\[S\d+\])|(\*([^*\s](?:[^*]*[^*\s])?)\*)/g

function renderInline(text: string, props: Props, keyPrefix: string): ReactNode[] {
  const out: ReactNode[] = []
  let last = 0
  let lastCitation: string | null = null
  let n = 0
  for (const m of text.matchAll(INLINE)) {
    const start = m.index ?? 0
    const between = text.slice(last, start)
    if (between) {
      out.push(between)
      if (between.trim()) lastCitation = null
    }
    last = start + m[0].length
    const key = `${keyPrefix}-${n++}`
    if (m[1]) {
      out.push(<code key={key} className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[0.85em] text-slate-900">{m[1].slice(1, -1)}</code>)
      lastCitation = null
    } else if (m[2]) {
      out.push(<strong key={key} className="font-semibold">{renderInline(m[3], props, key)}</strong>)
      lastCitation = null
    } else if (m[4]) {
      const id = m[4].slice(1, -1)
      if (id === lastCitation) continue // [S1][S1] -> one marker
      const node = props.renderCitation(id, key)
      if (node === null) out.push(m[4])
      else {
        out.push(node)
        lastCitation = id
      }
    } else if (m[5]) {
      out.push(<em key={key}>{renderInline(m[6], props, key)}</em>)
      lastCitation = null
    }
  }
  const rest = text.slice(last)
  if (rest) out.push(rest)
  return out
}

const HEADING_CLASS = ['text-base font-semibold', 'text-base font-semibold', 'text-sm font-semibold', 'text-sm font-semibold', 'text-sm font-medium', 'text-sm font-medium']

export function Markdown(props: Props) {
  const blocks = parseBlocks(props.text)
  return (
    <div className="space-y-2 text-sm leading-relaxed text-slate-800">
      {blocks.map((b, i) => {
        const key = `b${i}`
        switch (b.kind) {
          case 'heading':
            return <p key={key} className={`${HEADING_CLASS[b.level - 1]} text-slate-900`}>{renderInline(b.text, props, key)}</p>
          case 'code':
            return <pre key={key} className="max-h-64 overflow-auto rounded-md bg-slate-900 p-3 font-mono text-xs text-slate-100">{b.text}</pre>
          case 'list': {
            const Tag = b.ordered ? 'ol' : 'ul'
            return (
              <Tag key={key} className={`${b.ordered ? 'list-decimal' : 'list-disc'} space-y-1 pl-5`}>
                {b.items.map((item, j) => <li key={j}>{renderInline(item, props, `${key}-${j}`)}</li>)}
              </Tag>
            )
          }
          default:
            return <p key={key} className="whitespace-pre-wrap">{renderInline(b.text, props, key)}</p>
        }
      })}
    </div>
  )
}
