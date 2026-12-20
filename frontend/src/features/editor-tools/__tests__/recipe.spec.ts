import { describe, expect, it } from 'vitest'

import { CLASS_OPTIONS, CLASS_PRESETS, isPresetActive, togglePreset } from '../classes'
import {
  addOp,
  describeEffect,
  describeOp,
  emptyRecipe,
  findOp,
  formatClassList,
  isSelfIntersecting,
  moveOp,
  parseClassList,
  parseRecipe,
  removeOp,
  replaceOp,
  upsertClassFilter,
  validateOp,
  validateRecipe,
  type BoxOp,
  type ClassFilterOp,
  type PolygonOp,
  type Recipe,
} from '../recipe'

const filter: ClassFilterOp = {
  type: 'classFilter',
  keep: [2, 3, 4, 5, 6, 9],
  excludeOverlap: true,
}
const box: BoxOp = {
  type: 'box',
  center: [10, 20, 30],
  size: [40, 30, 20],
  rotationZ: 0,
  mode: 'inside',
}
const square: PolygonOp = {
  type: 'polygon',
  mode: 'inside',
  polygon: [
    [0, 0],
    [10, 0],
    [10, 10],
    [0, 10],
  ],
  zRange: null,
}

const recipeOf = (...ops: Recipe['ops']): Recipe => ({ version: 1, ops })

describe('editing a recipe', () => {
  it('adds, replaces, removes and moves steps without changing the original', () => {
    const start = recipeOf(filter, box)
    const added = addOp(start, square)
    expect(added.ops).toHaveLength(3)
    expect(start.ops).toHaveLength(2)

    expect(removeOp(added, 1).ops).toEqual([filter, square])
    expect(replaceOp(added, 1, square).ops).toEqual([filter, square, square])
    expect(moveOp(added, 2, 0).ops).toEqual([square, filter, box])
    expect(moveOp(added, 0, 2).ops).toEqual([box, square, filter])
  })

  it('ignores indexes that do not exist', () => {
    const start = recipeOf(filter, box)
    expect(removeOp(start, 5)).toBe(start)
    expect(replaceOp(start, -1, box)).toBe(start)
    expect(moveOp(start, 0, 2)).toBe(start)
    expect(moveOp(start, 1, 1)).toBe(start)
  })

  it('keeps one class filter: the second apply replaces the first in place', () => {
    const first = upsertClassFilter(recipeOf(box), filter)
    expect(first.ops).toEqual([box, filter])
    const next: ClassFilterOp = { ...filter, keep: [2], excludeOverlap: false }
    expect(upsertClassFilter(first, next).ops).toEqual([box, next])
    expect(findOp(first, 'classFilter')).toBe(1)
    expect(findOp(first, 'polygon')).toBe(-1)
  })
})

describe('validation', () => {
  it('accepts the three operations of the specification', () => {
    expect(validateRecipe(recipeOf(filter, box, square))).toEqual([])
    expect(validateOp({ ...square, mode: 'outside', zRange: { minZ: 0, maxZ: 9 } })).toEqual([])
  })

  it.each([
    [{ ...filter, keep: [] }, 'at least one class'],
    [{ ...filter, keep: [2, 2] }, 'once'],
    [{ ...filter, keep: [2, 300] }, '0 to 255'],
    [{ ...filter, keep: [2.5] }, '0 to 255'],
    [{ ...box, size: [10, 0, 10] as BoxOp['size'] }, 'above zero'],
    [{ ...box, center: [1, NaN, 3] as BoxOp['center'] }, 'centre'],
    [{ ...box, rotationZ: Infinity }, 'rotation'],
    [
      {
        ...square,
        polygon: [
          [0, 0],
          [1, 1],
        ] as [number, number][],
      },
      'at least 3',
    ],
    [{ ...square, zRange: { minZ: 5, maxZ: 5 } }, 'below the maximum'],
    [{ ...square, mode: 'around' as never }, 'inside or outside'],
  ])('rejects %j', (op, message) => {
    expect(validateOp(op).join(' ')).toContain(message)
  })

  it('rejects a polygon that crosses itself', () => {
    const bowtie: PolygonOp = {
      ...square,
      polygon: [
        [0, 0],
        [10, 10],
        [10, 0],
        [0, 10],
      ],
    }
    expect(isSelfIntersecting(bowtie.polygon)).toBe(true)
    expect(isSelfIntersecting(square.polygon)).toBe(false)
    expect(validateOp(bowtie).join(' ')).toContain('crosses itself')
  })

  it('numbers the step in the recipe errors', () => {
    expect(validateRecipe(recipeOf(filter, { ...box, size: [0, 1, 1] }))[0]).toMatch(/^Step 2:/)
  })
})

describe('parseRecipe', () => {
  it('treats a site that was never edited as an empty recipe', () => {
    expect(parseRecipe(null)).toEqual(emptyRecipe())
    expect(parseRecipe(undefined)).toEqual(emptyRecipe())
  })

  it('reads a stored recipe and refuses anything else', () => {
    expect(parseRecipe({ version: 1, ops: [filter] })).toEqual(recipeOf(filter))
    expect(() => parseRecipe({ version: 2, ops: [] })).toThrow('version')
    expect(() => parseRecipe({ version: 1 })).toThrow('operations')
    expect(() => parseRecipe({ version: 1, ops: [{ type: 'magic' }] })).toThrow('not valid')
  })
})

describe('class lists', () => {
  it('writes runs of three or more as ranges', () => {
    expect(formatClassList([2, 3, 4, 5, 6, 9])).toBe('2-6, 9')
    expect(formatClassList([9, 2, 3])).toBe('2, 3, 9')
    expect(formatClassList([])).toBe('')
  })

  it('reads numbers and ranges', () => {
    expect(parseClassList('2, 3-5, 9')).toEqual([2, 3, 4, 5, 9])
    expect(parseClassList('9 2 2')).toEqual([2, 9])
    expect(parseClassList('')).toEqual([])
    expect(parseClassList('5-3')).toBeNull()
    expect(parseClassList('2, x')).toBeNull()
    expect(parseClassList('256')).toBeNull()
  })
})

describe('summaries', () => {
  it('describes each operation', () => {
    expect(describeOp(filter)).toBe('Keep classes 2-6, 9; exclude overlap')
    expect(describeOp({ ...filter, keep: [2, 9], excludeOverlap: false })).toBe('Keep classes 2, 9')
    expect(describeOp(box)).toBe('Box 40 x 30 x 20 m')
    expect(describeOp({ ...box, size: [12.345, 1, 1], rotationZ: Math.PI / 6 })).toBe(
      'Box 12.35 x 1 x 1 m, rotated 30°',
    )
    expect(describeOp({ ...square, mode: 'outside' })).toBe('Polygon, remove inside, 4 vertices')
    expect(describeOp({ ...square, zRange: { minZ: 1, maxZ: 9.5 } })).toBe(
      'Polygon, keep inside, 4 vertices, Z 1 to 9.5 m',
    )
  })

  it('says in words what each operation does', () => {
    expect(describeEffect(box)).toContain('inside the box')
    expect(describeEffect({ ...square, mode: 'outside' })).toBe(
      'Removes the points inside the polygon',
    )
    expect(describeEffect({ ...square, mode: 'inside' })).toBe(
      'Keeps the points inside the polygon',
    )
    expect(describeEffect(filter)).toContain('overlap')
  })
})

describe('class presets', () => {
  it('lists the standard classes with the legend colours, without the overlap class', () => {
    const codes = CLASS_OPTIONS.map((option) => option.code)
    expect(codes).toEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14, 15, 16, 17, 18])
    expect(CLASS_OPTIONS.find((option) => option.code === 2)).toMatchObject({
      label: 'Ground',
      color: '#a0512d',
    })
    expect(CLASS_OPTIONS.find((option) => option.code === 9)?.color).toBe('#0000ff')
  })

  it('defines the presets of the brief', () => {
    const byId = Object.fromEntries(CLASS_PRESETS.map((preset) => [preset.id, preset.classes]))
    expect(byId).toEqual({
      ground: [2],
      water: [9],
      vegetation: [3, 4, 5],
      buildings: [6],
      cloudcompare: [2, 3, 4, 5, 6, 9],
    })
  })

  it('adds and removes a preset, and an exclusive one replaces the selection', () => {
    const ground = CLASS_PRESETS.find((preset) => preset.id === 'ground')!
    const vegetation = CLASS_PRESETS.find((preset) => preset.id === 'vegetation')!
    const cloudcompare = CLASS_PRESETS.find((preset) => preset.id === 'cloudcompare')!

    expect(togglePreset(vegetation, [2])).toEqual([2, 3, 4, 5])
    expect(togglePreset(vegetation, [2, 3, 4, 5])).toEqual([2])
    expect(isPresetActive(ground, [2, 9])).toBe(true)
    expect(isPresetActive(vegetation, [3, 4])).toBe(false)
    expect(togglePreset(cloudcompare, [1, 7])).toEqual([2, 3, 4, 5, 6, 9])
  })
})
