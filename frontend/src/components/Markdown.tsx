/**
 * A small Markdown reader for offer descriptions and the assistant's answers: # headings,
 * **bold**, *italic*, `code`, [links](https://...), "- " and "1. " lists and --- lines.
 * It builds React elements (never HTML strings), so text from a job board or from the model
 * can't inject markup. Anything else stays plain text.
 */
import type { ReactNode } from 'react'

const INLINE =
  /`([^`]+)`|\*\*(.+?)\*\*|__(.+?)__|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|\*([^\s*](?:[^*]*[^\s*])?)\*/g

function inline(text: string): ReactNode[] {
  const parts: ReactNode[] = []
  let last = 0
  for (const match of text.matchAll(INLINE)) {
    const at = match.index
    if (at > last) parts.push(text.slice(last, at))
    const [, code, bold, boldAlt, label, href, italic] = match
    if (code !== undefined) parts.push(<code key={at}>{code}</code>)
    else if (bold !== undefined || boldAlt !== undefined)
      parts.push(<strong key={at}>{inline(bold ?? boldAlt)}</strong>)
    else if (label !== undefined)
      parts.push(
        <a key={at} href={href} target="_blank" rel="noreferrer">
          {label}
        </a>,
      )
    else parts.push(<em key={at}>{italic}</em>)
    last = at + match[0].length
  }
  if (last < text.length) parts.push(text.slice(last))
  return parts
}

const HEADING = /^\s*(#{1,6})\s+(.*?)\s*#*\s*$/
const RULE = /^\s*([-*_])(\s*\1){2,}\s*$/
const BULLET = /^\s*[-*+•]\s+/
const NUMBER = /^\s*\d+[.)]\s+/

export function Markdown({ text, className }: { text: string; className?: string }) {
  const blocks: ReactNode[] = []
  let lines: string[] = []
  let items: string[] = []
  let ordered = false

  const flush = () => {
    const key = blocks.length
    if (lines.length) {
      blocks.push(
        <p key={key}>
          {lines.map((line, i) => (
            <span key={i}>
              {i > 0 && <br />}
              {inline(line)}
            </span>
          ))}
        </p>,
      )
      lines = []
    }
    if (items.length) {
      const list = items.map((item, i) => <li key={i}>{inline(item)}</li>)
      blocks.push(ordered ? <ol key={key}>{list}</ol> : <ul key={key}>{list}</ul>)
      items = []
    }
  }

  for (const line of text.replace(/\r\n?/g, '\n').split('\n')) {
    const heading = HEADING.exec(line)
    const isNumber = NUMBER.test(line)
    if (heading) {
      flush()
      // the page already has its own h1/h2, so the text's headings start one level lower
      const Tag = heading[1].length <= 2 ? 'h3' : 'h4'
      blocks.push(<Tag key={blocks.length}>{inline(heading[2])}</Tag>)
    } else if (RULE.test(line)) {
      flush()
      blocks.push(<hr key={blocks.length} />)
    } else if (BULLET.test(line) || isNumber) {
      if (lines.length || (items.length && ordered !== isNumber)) flush()
      ordered = isNumber
      items.push(line.replace(isNumber ? NUMBER : BULLET, ''))
    } else if (!line.trim()) {
      flush()
    } else {
      if (items.length) flush()
      lines.push(line.trim())
    }
  }
  flush()
  return <div className={className ? `md ${className}` : 'md'}>{blocks}</div>
}
