import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { MethodChip } from './index.jsx'

const method = {
  id: 'readiness', version: '2.0', grade: 'H', grade_label: 'Signal heuristic',
  summary: 'HRV and resting HR against your own normal range.', refs: ['Plews et al. 2013, Sports Med 43:773'],
}

describe('MethodChip', () => {
  it('reveals grade, summary and citations on demand', () => {
    render(<MethodChip method={method} />)
    const button = screen.getByRole('button', { name: /How this is calculated \(Signal heuristic\)/ })
    expect(screen.queryByRole('tooltip')).toBeNull()
    fireEvent.click(button)
    const tip = screen.getByRole('tooltip')
    expect(tip.textContent).toContain('Signal heuristic · v2.0')
    expect(tip.textContent).toContain('Plews et al. 2013')
  })

  it('renders nothing without a method', () => {
    const { container } = render(<MethodChip method={null} />)
    expect(container.innerHTML).toBe('')
  })
})
