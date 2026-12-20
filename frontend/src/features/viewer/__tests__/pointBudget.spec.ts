import { describe, expect, it } from 'vitest'

import { LIGHT_POINT_BUDGET } from '../deviceProfile'
import {
  DEFAULT_VIEWER_SETTINGS,
  POINT_BUDGETS,
  pointBudgetLabel,
  stepPointBudget,
} from '../viewerSettings'

describe('point budgets', () => {
  it('are listed smallest first, with Standard as the default and Light for tablets', () => {
    const values = POINT_BUDGETS.map((budget) => budget.value as number)
    expect(values).toEqual([...values].sort((a, b) => a - b))
    expect(DEFAULT_VIEWER_SETTINGS.pointBudget).toBe(1_000_000)
    expect(values).toContain(LIGHT_POINT_BUDGET)
  })

  it('step up and down and stop at the ends', () => {
    expect(stepPointBudget(1_000_000, 1)).toBe(2_000_000)
    expect(stepPointBudget(1_000_000, -1)).toBe(500_000)
    expect(stepPointBudget(100_000, -1)).toBe(100_000)
    expect(stepPointBudget(8_000_000, 1)).toBe(8_000_000)
    // A value between two steps (an older setting) moves to the neighbour on that side.
    expect(stepPointBudget(1_500_000, 1)).toBe(2_000_000)
    expect(stepPointBudget(1_500_000, -1)).toBe(1_000_000)
  })

  it('name a budget for the feedback label', () => {
    expect(pointBudgetLabel(2_000_000)).toBe('High (2M points)')
    expect(pointBudgetLabel(1_234_567)).toBe('1,234,567 points')
  })
})
