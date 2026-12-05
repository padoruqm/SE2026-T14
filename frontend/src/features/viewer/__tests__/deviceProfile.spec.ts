import { afterEach, describe, expect, it, vi } from 'vitest'

import { LIGHT_POINT_BUDGET, lightBudgetReason, readDevice } from '../deviceProfile'

afterEach(() => vi.unstubAllGlobals())

describe('lightBudgetReason', () => {
  it('picks the light budget on a touch device with 4 GB or less', () => {
    expect(LIGHT_POINT_BUDGET).toBe(300_000)
    expect(lightBudgetReason({ touch: true, memoryGb: 4 })).toMatch(/touch device \(4 GB/)
    expect(lightBudgetReason({ touch: true, memoryGb: 2 })).not.toBeNull()
  })

  it('keeps the standard budget with more memory, without touch, or when memory is unknown', () => {
    expect(lightBudgetReason({ touch: true, memoryGb: 8 })).toBeNull()
    expect(lightBudgetReason({ touch: false, memoryGb: 2 })).toBeNull()
    expect(lightBudgetReason({ touch: true, memoryGb: null })).toBeNull()
  })
})

describe('readDevice', () => {
  it('reads a coarse pointer with touch points and the reported memory', () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(pointer: coarse)' }))
    vi.stubGlobal('navigator', { maxTouchPoints: 5, deviceMemory: 4 })
    expect(readDevice()).toEqual({ touch: true, memoryGb: 4 })
  })

  it('reports no touch for a mouse and unknown memory where the browser hides it', () => {
    vi.stubGlobal('matchMedia', () => ({ matches: false }))
    vi.stubGlobal('navigator', { maxTouchPoints: 0 })
    expect(readDevice()).toEqual({ touch: false, memoryGb: null })
  })
})
