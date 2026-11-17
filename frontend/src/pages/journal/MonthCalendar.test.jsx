import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { MonthCalendar } from './MonthCalendar.jsx'

const day = (date, extra = {}) => ({
  date, activities: [], training_seconds: 0, load: 0, steps: 9500, step_goal: 9000, step_goal_met: true,
  sleep_score: 80, readiness: null, entry: null, ...extra,
})

const days = [
  day('2026-11-01'),
  day('2026-11-02', { activities: [{ activity_id: 'a', sport: 'Run', name: 'Run', is_pr: true }], load: 80, entry: { mood: 4, energy: 3, tags: [], has_note: true } }),
  day('2026-11-03'),
]

describe('MonthCalendar', () => {
  it('describes each day for screen readers and marks future days disabled', () => {
    render(<MonthCalendar month="2026-11" days={days} layer="training" selected={null} onSelect={() => {}} today="2026-11-03" />)
    expect(screen.getByRole('gridcell', { name: /Monday, November 2.*Run.*journal entry/ })).toBeTruthy()
    const future = screen.getAllByRole('gridcell').filter(c => c.getAttribute('aria-disabled') === 'true')
    expect(future).toHaveLength(27)
  })

  it('moves focus with arrow keys and selects with Enter', () => {
    const onSelect = vi.fn()
    render(<MonthCalendar month="2026-11" days={days} layer="steps" selected="2026-11-02" onSelect={onSelect} today="2026-11-03" />)
    const current = screen.getByRole('gridcell', { name: /November 2;/ })
    expect(current.tabIndex).toBe(0)
    current.focus()
    fireEvent.keyDown(current, { key: 'ArrowRight' })
    expect(document.activeElement).toBe(screen.getByRole('gridcell', { name: /November 3;/ }))
    fireEvent.keyDown(document.activeElement, { key: 'Enter' })
    expect(onSelect).toHaveBeenCalledWith('2026-11-03')
  })
})
