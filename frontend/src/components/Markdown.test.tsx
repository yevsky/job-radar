import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'

import { Markdown } from './Markdown'

afterEach(cleanup)

describe('Markdown', () => {
  it('shows bold, links and lists', () => {
    const { container } = render(
      <Markdown text={'I found:\n\n1. **Junior Dev** at X\n- [View](https://example.com/1)'} />,
    )
    expect(container.querySelector('strong')?.textContent).toBe('Junior Dev')
    expect(container.querySelector('a')?.getAttribute('href')).toBe('https://example.com/1')
    expect(container.querySelectorAll('li')).toHaveLength(2)
    expect(container.querySelector('ol')).not.toBeNull()
    expect(container.querySelector('ul')).not.toBeNull()
  })

  it('reads a job posting: headings, line breaks, italic and code', () => {
    const { container } = render(
      <Markdown
        text={
          '# Middle Python Developer\n\n**Company:** TechNova\n**Location:** Wrocław\n\n## About the role\n\nWork with *FastAPI* and `asyncio`.\n\n---\n- Python\n- SQL'
        }
      />,
    )
    expect(container.querySelector('h3')?.textContent).toBe('Middle Python Developer')
    expect(container.querySelectorAll('h3')).toHaveLength(2)
    expect(container.querySelectorAll('strong')).toHaveLength(2)
    expect(container.querySelector('p br')).not.toBeNull()
    expect(container.querySelector('em')?.textContent).toBe('FastAPI')
    expect(container.querySelector('code')?.textContent).toBe('asyncio')
    expect(container.querySelector('hr')).not.toBeNull()
    expect(container.querySelectorAll('li')).toHaveLength(2)
    expect(container.textContent).not.toContain('**')
    expect(container.textContent).not.toContain('#')
  })

  it('keeps HTML as text and drops unsafe links', () => {
    const { container } = render(
      <Markdown text={'<img src=x onerror=alert(1)> [x](javascript:alert(1))'} />,
    )
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('a')).toBeNull()
  })

  it('leaves single asterisks and snake_case alone', () => {
    const { container } = render(<Markdown text={'5 * 3 = 15, use snake_case_names'} />)
    expect(container.querySelector('em')).toBeNull()
    expect(container.textContent).toBe('5 * 3 = 15, use snake_case_names')
  })
})
