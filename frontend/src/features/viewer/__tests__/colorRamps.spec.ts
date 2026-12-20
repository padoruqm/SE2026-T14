import { describe, expect, it } from 'vitest'

import { COLOR_RAMPS, nextColorRamp, potreeGradient, rampCss } from '../colorRamps'

describe('colour ramps', () => {
  it('cycle through every ramp and back', () => {
    let id = COLOR_RAMPS[0]!.id
    const seen = [id]
    for (let i = 0; i < COLOR_RAMPS.length; i++) seen.push((id = nextColorRamp(id)))
    expect(seen[seen.length - 1]).toBe(COLOR_RAMPS[0]!.id)
    expect(new Set(seen).size).toBe(COLOR_RAMPS.length)
    expect(nextColorRamp('spectral', -1)).toBe(COLOR_RAMPS[COLOR_RAMPS.length - 1]!.id)
  })

  it('give Potree the same steps every time, from 0 to 1', () => {
    const steps = potreeGradient('viridis')
    expect(potreeGradient('viridis')).toBe(steps)
    expect(steps[0]![0]).toBe(0)
    expect(steps[steps.length - 1]![0]).toBe(1)
    expect(steps[0]![1].getHexString()).toBe('440154')
    expect(rampCss('grayscale')).toBe('linear-gradient(90deg, #000000, #ffffff)')
  })
})
