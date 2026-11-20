import { describe, expect, it } from 'vitest'
import { addDays, forecastsStatus, illnessLevel, latestByTarget, servedBy, skillPercent } from './predictions.js'

describe('predictions helpers', () => {
  it('tells baselines from models', () => {
    expect(servedBy('mean7@2026-11-18')).toEqual({ name: 'mean7', isBaseline: true, label: 'your 7-day average' })
    expect(servedBy('ridge@2026-11-18').isBaseline).toBe(false)
    expect(servedBy(undefined).isBaseline).toBe(false)
  })

  it('keeps the newest forecast per target for one model', () => {
    const items = [
      { model: 'm', target: 'a', target_date: '2026-11-19', point: 1 },
      { model: 'm', target: 'a', target_date: '2026-11-20', point: 2 },
      { model: 'other', target: 'a', target_date: '2026-11-21', point: 3 },
    ]
    expect(latestByTarget(items, 'm').a.point).toBe(2)
  })

  it('reports skill only when better than naive', () => {
    expect(skillPercent(0.695)).toBe(31)
    expect(skillPercent(1.2)).toBeNull()
    expect(skillPercent(null)).toBeNull()
  })

  it('maps illness scores to levels and adds days to dates', () => {
    expect([illnessLevel(1.06), illnessLevel(1.5), illnessLevel(3)]).toEqual(['normal', 'watch', 'alert'])
    expect(addDays('2026-11-20', 577)).toBe('2028-06-19')
  })

  it('describes the forecasts setting', () => {
    const now = Date.parse('2026-11-20T12:00:00Z')
    expect(forecastsStatus({ enabled: false }, now).state).toBe('off')
    expect(forecastsStatus({ enabled: true, last_prediction_at: null }, now).state).toBe('waiting')
    expect(forecastsStatus({ enabled: true, last_prediction_at: '2026-11-20T06:30:00Z' }, now)).toEqual({ state: 'ok', label: 'On · last forecast 6h ago' })
    expect(forecastsStatus({ enabled: true, last_prediction_at: '2026-11-17T06:30:00Z' }, now).state).toBe('quiet')
  })
})
