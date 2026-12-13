import { describe, expect, it } from 'vitest'

import {
  CLASS_VIEW_PRESETS,
  allVisible,
  applyClassPreset,
  showOnly,
  toggleClass,
} from '@/features/viewer/classVisibility'

import { overlapIsClass12, sameClassFilter, shownClassesToFilter } from '../classFilterBridge'

// The classes of the real "Surf Beach" build (Kiama 2011, LAS 1.2, no recipe yet).
const KIAMA = [2, 3, 4, 5, 6, 7, 9, 10, 12]
// The Kiama 2018 marine tile (LAS 1.4, point format 6).
const KIAMA_2018 = [1, 2, 3, 4, 5, 6, 7, 9, 10, 14, 15, 16, 17]
const preset = (id: string) => applyClassPreset(CLASS_VIEW_PRESETS.find((item) => item.id === id)!)
const las12 = { present: KIAMA, overlapAsClass12: true, current: null }

describe('shownClassesToFilter', () => {
  it('drops overlap with excludeOverlap when class 12 is hidden on LAS 1.2 data', () => {
    expect(shownClassesToFilter(toggleClass(allVisible(), 12), las12)).toEqual({
      op: { type: 'classFilter', keep: [2, 3, 4, 5, 6, 7, 9, 10], excludeOverlap: true },
      notes: [],
    })
  })

  it('turns the CloudCompare keep set into the filter of the acceptance run', () => {
    expect(shownClassesToFilter(preset('cloudcompare'), las12).op).toEqual({
      type: 'classFilter',
      keep: [2, 3, 4, 5, 6, 9],
      excludeOverlap: true,
    })
  })

  it('keeps only classes that are in the build', () => {
    expect(shownClassesToFilter(preset('ground-water'), las12).op).toEqual({
      type: 'classFilter',
      keep: [2, 9],
      excludeOverlap: true,
    })
    expect(shownClassesToFilter(toggleClass(preset('vegetation'), 4), las12).op?.keep).toEqual([
      3, 5,
    ])
  })

  it('keeps class 0 when overlap is shown, because PDAL reads LAS 1.2 overlap as class 0', () => {
    const step = shownClassesToFilter(toggleClass(allVisible(), 9), las12)
    expect(step.op).toEqual({
      type: 'classFilter',
      keep: [0, 2, 3, 4, 5, 6, 7, 10],
      excludeOverlap: false,
    })
    expect(step.notes).toEqual([
      'Overlap (12) is shown, so the step keeps class 0: PDAL reads LAS 1.2 overlap points as class 0 with the overlap flag.',
    ])
    expect(shownClassesToFilter(showOnly([12]), las12).op).toEqual({
      type: 'classFilter',
      keep: [0],
      excludeOverlap: false,
    })
  })

  it('says so when class 0 is in the data and hidden but overlap is shown', () => {
    const step = shownClassesToFilter(toggleClass(allVisible(), 0), {
      ...las12,
      present: [0, 2, 12],
    })
    expect(step.op?.keep).toEqual([0, 2])
    expect(step.notes[0]).toContain('Points never classified (0) stay in too.')
  })

  it('keeps excluding overlap that an earlier build already removed', () => {
    const step = shownClassesToFilter(allVisible(), { ...las12, present: [2, 3, 9] })
    expect(step.op).toEqual({ type: 'classFilter', keep: [2, 3, 9], excludeOverlap: true })
    expect(step.notes).toEqual(['There are no overlap points (12) in this build; they stay out.'])
  })

  it('treats 12 as an ordinary class on LAS 1.4 data and keeps the recipe overlap flag', () => {
    const hidden = [14, 15, 16].reduce(toggleClass, allVisible())
    const step = shownClassesToFilter(hidden, {
      present: KIAMA_2018,
      overlapAsClass12: false,
      current: { type: 'classFilter', keep: [2], excludeOverlap: true },
    })
    expect(step.op).toEqual({
      type: 'classFilter',
      keep: [1, 2, 3, 4, 5, 6, 7, 9, 10, 17],
      excludeOverlap: true,
    })
    expect(
      shownClassesToFilter(allVisible(), {
        present: [2, 12],
        overlapAsClass12: false,
        current: null,
      }).op,
    ).toEqual({ type: 'classFilter', keep: [2, 12], excludeOverlap: false })
  })

  it('falls back to the standard classes without a histogram', () => {
    const step = shownClassesToFilter(preset('ground'), {
      present: null,
      overlapAsClass12: true,
      current: null,
    })
    expect(step.op).toEqual({ type: 'classFilter', keep: [2], excludeOverlap: true })
    expect(step.notes[0]).toContain('standard classes 0 to 18')
  })

  it('gives no op when nothing in the site is shown', () => {
    expect(shownClassesToFilter(preset('none'), las12)).toEqual({ op: null, notes: [] })
    expect(shownClassesToFilter(preset('buildings'), { ...las12, present: [2, 9] }).op).toBeNull()
  })
})

describe('helpers', () => {
  it('tells LAS 1.2 style data from point formats with classification flags', () => {
    expect(overlapIsClass12(['position', 'classification'])).toBe(true)
    expect(overlapIsClass12(['classification', 'classification flags'])).toBe(false)
  })

  it('compares filters by what they keep', () => {
    const a = { type: 'classFilter' as const, keep: [2, 9], excludeOverlap: true }
    expect(sameClassFilter(a, { ...a, keep: [9, 2] })).toBe(true)
    expect(sameClassFilter(a, { ...a, excludeOverlap: false })).toBe(false)
    expect(sameClassFilter(a, null)).toBe(false)
    expect(sameClassFilter(null, null)).toBe(true)
  })
})
