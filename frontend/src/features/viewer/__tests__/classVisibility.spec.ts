import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  CLASS_VIEW_PRESETS,
  allVisible,
  applyClassPreset,
  classCountsFromMetadata,
  classificationScheme,
  fetchClassCounts,
  hiddenCount,
  invertClasses,
  isAllVisible,
  isClassVisible,
  matchingPreset,
  presentClasses,
  showOnly,
  soloClass,
  toggleClass,
} from '../classVisibility'

const preset = (id: string) => CLASS_VIEW_PRESETS.find((item) => item.id === id)!
const STANDARD = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]

describe('class visibility', () => {
  it('starts with every class visible, the codes above 18 included', () => {
    const visibility = allVisible()
    expect(isAllVisible(visibility)).toBe(true)
    expect(STANDARD.every((code) => isClassVisible(visibility, code))).toBe(true)
    expect(isClassVisible(visibility, 64)).toBe(true)
  })

  it('toggles one class, and the codes above 18 as one row', () => {
    const water = toggleClass(allVisible(), 9)
    expect(water).toEqual({ hidden: [9], hideOthers: false })
    expect(isClassVisible(water, 9)).toBe(false)
    expect(toggleClass(toggleClass(water, 12), 9)).toEqual({ hidden: [12], hideOthers: false })
    const others = toggleClass(allVisible(), 'others')
    expect(isClassVisible(others, 64)).toBe(false)
    expect(isClassVisible(others, 2)).toBe(true)
  })

  it('applies the presets as exact visible sets', () => {
    const shown = (id: string) =>
      [...STANDARD, 64].filter((code) => isClassVisible(applyClassPreset(preset(id)), code))
    expect(shown('all')).toEqual([...STANDARD, 64])
    expect(shown('none')).toEqual([])
    expect(shown('ground')).toEqual([2])
    expect(shown('ground-water')).toEqual([2, 9])
    expect(shown('vegetation')).toEqual([3, 4, 5])
    expect(shown('buildings')).toEqual([6])
    expect(shown('cloudcompare')).toEqual([2, 3, 4, 5, 6, 9])
  })

  it('recognises the preset a visibility matches, whatever order the codes are in', () => {
    expect(matchingPreset(allVisible())?.id).toBe('all')
    const ground = applyClassPreset(preset('ground'))
    expect(matchingPreset({ ...ground, hidden: [...ground.hidden].reverse() })?.id).toBe('ground')
    expect(matchingPreset(toggleClass(allVisible(), 9))).toBeNull()
  })

  it('inverts the visible set, the other codes included', () => {
    const inverted = invertClasses(showOnly([2, 9]))
    expect(STANDARD.filter((code) => isClassVisible(inverted, code))).toEqual(
      STANDARD.filter((code) => code !== 2 && code !== 9),
    )
    expect(isClassVisible(inverted, 200)).toBe(true)
    expect(invertClasses(invertClasses(showOnly([2, 9])))).toEqual(showOnly([2, 9]))
    expect(invertClasses(allVisible())).toEqual(applyClassPreset(preset('none')))
  })

  it('solos a class, and soloing it again shows everything', () => {
    const solo = soloClass(toggleClass(allVisible(), 3), 6)
    expect(STANDARD.filter((code) => isClassVisible(solo, code))).toEqual([6])
    expect(solo.hideOthers).toBe(true)
    expect(soloClass(solo, 6)).toEqual(allVisible())
    const others = soloClass(allVisible(), 'others')
    expect(STANDARD.some((code) => isClassVisible(others, code))).toBe(false)
    expect(isClassVisible(others, 77)).toBe(true)
  })

  it('counts the hidden classes among the codes present in the data', () => {
    expect(hiddenCount(showOnly([2, 9]), [2, 3, 9, 12, 64])).toBe(3)
    expect(hiddenCount(allVisible(), [2, 3])).toBe(0)
  })
})

describe('classificationScheme', () => {
  it('has an entry for every code so that no code falls back to code % 32', () => {
    const scheme = classificationScheme(toggleClass(allVisible(), 12))
    expect(Object.keys(scheme)).toHaveLength(257)
    expect(scheme[12]!.visible).toBe(false)
    expect(scheme[44]!.visible).toBe(true)
    expect(scheme[44]!.color).toEqual([0.3, 0.6, 0.6, 0.5])
  })

  it("keeps Potree's own colours and hides through the visible flag", () => {
    const scheme = classificationScheme(showOnly([2, 9]))
    expect(scheme[2]).toEqual({ visible: true, name: '2', color: [0.63, 0.32, 0.18, 1] })
    expect(scheme[9]!.visible).toBe(true)
    expect(scheme[3]!.visible).toBe(false)
    expect(scheme[12]).toMatchObject({ visible: false, color: [1, 1, 0, 1] })
    expect(scheme[14]).toMatchObject({ visible: false, color: [0.3, 0.6, 0.6, 0.5] })
    expect(scheme[100]!.visible).toBe(false)
    expect(scheme.DEFAULT!.visible).toBe(false)
  })
})

describe('class counts', () => {
  const metadata = {
    attributes: [
      { name: 'position' },
      {
        name: 'classification',
        histogram: [0, 0, 80007, 7409, 0, 0, 0, 0, 0, 165719, 0, 0, 69743],
      },
    ],
  }

  afterEach(() => vi.unstubAllGlobals())

  it("reads PotreeConverter's histogram from metadata.json", () => {
    const counts = classCountsFromMetadata(metadata)
    expect(counts).toEqual({ 2: 80007, 3: 7409, 9: 165719, 12: 69743 })
    expect(presentClasses(counts)).toEqual([2, 3, 9, 12])
  })

  it('gives null without a histogram', () => {
    expect(classCountsFromMetadata({ attributes: [{ name: 'classification' }] })).toBeNull()
    expect(classCountsFromMetadata(null)).toBeNull()
    expect(presentClasses(null)).toBeNull()
  })

  it('fetches the histogram and gives null when the request fails', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(async () => new Response(JSON.stringify(metadata))),
    )
    await expect(fetchClassCounts('/m.json')).resolves.toMatchObject({ 12: 69743 })
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(async () => {
        throw new TypeError('offline')
      }),
    )
    await expect(fetchClassCounts('/m.json')).resolves.toBeNull()
  })
})
