// The site recipe (docs/ARCHITECTURE.md): an ordered, non-destructive list of
// operations that the build applies to the points inside the site polygon.
// Everything here is pure: each function returns a new recipe.

export type Vec3Tuple = [number, number, number]

export interface ClassFilterOp {
  type: 'classFilter'
  keep: number[]
  excludeOverlap: boolean
}

export interface BoxOp {
  type: 'box'
  center: Vec3Tuple
  size: Vec3Tuple
  /** Radians, counter-clockwise seen from above, about the box centre. */
  rotationZ: number
  mode: 'inside'
}

/** Which side of the polygon the points are kept on. */
export type PolygonMode = 'inside' | 'outside'

export interface PolygonOp {
  type: 'polygon'
  mode: PolygonMode
  polygon: [number, number][]
  zRange: { minZ: number; maxZ: number } | null
}

export type RecipeOp = ClassFilterOp | BoxOp | PolygonOp
export type RecipeOpType = RecipeOp['type']

export interface Recipe {
  version: 1
  ops: RecipeOp[]
}

export class RecipeError extends Error {}

export function emptyRecipe(): Recipe {
  return { version: 1, ops: [] }
}

const isNumber = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value)

const isTuple = (value: unknown, length: number): value is number[] =>
  Array.isArray(value) && value.length === length && value.every(isNumber)

/** Class codes are one byte in LAS 1.2 to 1.4 (0 to 255). */
export const MAX_CLASS_CODE = 255
export const MIN_POLYGON_VERTICES = 3

function segmentsCross(
  a: readonly number[],
  b: readonly number[],
  c: readonly number[],
  d: readonly number[],
): boolean {
  const orient = (p: readonly number[], q: readonly number[], r: readonly number[]) =>
    Math.sign((q[0]! - p[0]!) * (r[1]! - p[1]!) - (q[1]! - p[1]!) * (r[0]! - p[0]!))
  return orient(a, b, c) !== orient(a, b, d) && orient(c, d, a) !== orient(c, d, b)
}

/** True when two edges of the closed ring that do not share a vertex cross each other. */
export function isSelfIntersecting(polygon: readonly (readonly number[])[]): boolean {
  const n = polygon.length
  if (n < 4) return false
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      const adjacent = j === i + 1 || (i === 0 && j === n - 1)
      if (adjacent) continue
      if (segmentsCross(polygon[i]!, polygon[(i + 1) % n]!, polygon[j]!, polygon[(j + 1) % n]!)) {
        return true
      }
    }
  }
  return false
}

/** The problems with one operation, as sentences for the person editing. Empty when it is valid. */
export function validateOp(op: RecipeOp): string[] {
  const errors: string[] = []
  switch (op.type) {
    case 'classFilter':
      if (!Array.isArray(op.keep) || op.keep.length === 0) {
        errors.push('Choose at least one class to keep.')
      } else if (
        !op.keep.every((code) => Number.isInteger(code) && code >= 0 && code <= MAX_CLASS_CODE)
      ) {
        errors.push(`Class codes are whole numbers from 0 to ${MAX_CLASS_CODE}.`)
      } else if (new Set(op.keep).size !== op.keep.length) {
        errors.push('Each class can only be listed once.')
      }
      if (typeof op.excludeOverlap !== 'boolean') errors.push('Overlap handling must be on or off.')
      break
    case 'box':
      if (!isTuple(op.center, 3)) errors.push('The box centre needs three numbers.')
      if (!isTuple(op.size, 3)) errors.push('The box size needs three numbers.')
      else if (op.size.some((side) => side <= 0)) errors.push('Every box side must be above zero.')
      if (!isNumber(op.rotationZ)) errors.push('The box rotation must be a number.')
      if (op.mode !== 'inside') errors.push('A box keeps the points inside it.')
      break
    case 'polygon':
      if (op.mode !== 'inside' && op.mode !== 'outside') {
        errors.push('Choose whether to keep the points inside or outside the polygon.')
      }
      if (!Array.isArray(op.polygon) || !op.polygon.every((vertex) => isTuple(vertex, 2))) {
        errors.push('Every polygon vertex needs an x and a y.')
      } else if (op.polygon.length < MIN_POLYGON_VERTICES) {
        errors.push(`A polygon needs at least ${MIN_POLYGON_VERTICES} vertices.`)
      } else if (isSelfIntersecting(op.polygon)) {
        errors.push('The polygon crosses itself. Undo the last vertices and draw it again.')
      }
      if (op.zRange !== null) {
        if (!isNumber(op.zRange?.minZ) || !isNumber(op.zRange?.maxZ)) {
          errors.push('The height range needs a minimum and a maximum.')
        } else if (op.zRange.minZ >= op.zRange.maxZ) {
          errors.push('The minimum height must be below the maximum.')
        }
      }
      break
    default:
      errors.push('Unknown operation.')
  }
  return errors
}

export function validateRecipe(recipe: Recipe): string[] {
  if (recipe.version !== 1) return ['Unsupported recipe version.']
  return recipe.ops.flatMap((op, index) =>
    validateOp(op).map((error) => `Step ${index + 1}: ${error}`),
  )
}

/** Accepts what the server stores: null (never edited) or a version 1 recipe. Anything else throws. */
export function parseRecipe(value: unknown): Recipe {
  if (value === null || value === undefined) return emptyRecipe()
  if (typeof value !== 'object' || (value as Recipe).version !== 1) {
    throw new RecipeError('The site recipe has an unsupported version.')
  }
  const ops = (value as Recipe).ops
  if (!Array.isArray(ops)) throw new RecipeError('The site recipe has no list of operations.')
  const recipe: Recipe = { version: 1, ops: ops as RecipeOp[] }
  const errors = validateRecipe(recipe)
  if (errors.length > 0) throw new RecipeError(`The site recipe is not valid. ${errors[0]}`)
  return recipe
}

export function addOp(recipe: Recipe, op: RecipeOp): Recipe {
  return { ...recipe, ops: [...recipe.ops, op] }
}

export function removeOp(recipe: Recipe, index: number): Recipe {
  if (index < 0 || index >= recipe.ops.length) return recipe
  return { ...recipe, ops: recipe.ops.filter((_, i) => i !== index) }
}

export function replaceOp(recipe: Recipe, index: number, op: RecipeOp): Recipe {
  if (index < 0 || index >= recipe.ops.length) return recipe
  return { ...recipe, ops: recipe.ops.map((existing, i) => (i === index ? op : existing)) }
}

/** Move the op at `from` so it ends up at index `to`. */
export function moveOp(recipe: Recipe, from: number, to: number): Recipe {
  const last = recipe.ops.length - 1
  if (from < 0 || from > last || to < 0 || to > last || from === to) return recipe
  const ops = [...recipe.ops]
  const [moved] = ops.splice(from, 1)
  ops.splice(to, 0, moved!)
  return { ...recipe, ops }
}

/** Index of the first op of this type, or -1. */
export function findOp(recipe: Recipe, type: RecipeOpType): number {
  return recipe.ops.findIndex((op) => op.type === type)
}

/** A recipe has one class filter: applying again replaces it where it is, otherwise it is added. */
export function upsertClassFilter(recipe: Recipe, op: ClassFilterOp): Recipe {
  const index = findOp(recipe, 'classFilter')
  return index === -1 ? addOp(recipe, op) : replaceOp(recipe, index, op)
}

/** Sorted, de-duplicated codes. */
export function normalizeClasses(codes: readonly number[]): number[] {
  return [...new Set(codes)].sort((a, b) => a - b)
}

/** `[2, 3, 4, 5, 9]` becomes "2-5, 9"; runs of two stay as separate numbers. */
export function formatClassList(codes: readonly number[]): string {
  const sorted = normalizeClasses(codes)
  const parts: string[] = []
  for (let i = 0; i < sorted.length;) {
    let end = i
    while (end + 1 < sorted.length && sorted[end + 1] === sorted[end]! + 1) end++
    if (end - i >= 2) parts.push(`${sorted[i]}-${sorted[end]}`)
    else for (let k = i; k <= end; k++) parts.push(String(sorted[k]))
    i = end + 1
  }
  return parts.join(', ')
}

/** Parses "2, 3-5, 9" (commas or spaces). Returns null when any part is not a class or range. */
export function parseClassList(text: string): number[] | null {
  const codes: number[] = []
  for (const part of text.split(/[\s,;]+/).filter(Boolean)) {
    const match = /^(\d{1,3})(?:\s*-\s*(\d{1,3}))?$/.exec(part)
    if (!match) return null
    const from = Number(match[1])
    const to = match[2] === undefined ? from : Number(match[2])
    if (from > to || to > MAX_CLASS_CODE) return null
    for (let code = from; code <= to; code++) codes.push(code)
  }
  return normalizeClasses(codes)
}

/** Up to two decimals, no trailing zeros. */
export function formatNumber(value: number): string {
  return String(Math.round(value * 100) / 100)
}

const toDegrees = (radians: number) => (radians * 180) / Math.PI

export function describeOp(op: RecipeOp): string {
  switch (op.type) {
    case 'classFilter':
      return `Keep classes ${formatClassList(op.keep) || 'none'}${op.excludeOverlap ? '; exclude overlap' : ''}`
    case 'box': {
      const size = op.size.map(formatNumber).join(' x ')
      const turn = op.rotationZ === 0 ? '' : `, rotated ${formatNumber(toDegrees(op.rotationZ))}°`
      return `Box ${size} m${turn}`
    }
    case 'polygon': {
      const count = op.polygon.length
      const height = op.zRange
        ? `, Z ${formatNumber(op.zRange.minZ)} to ${formatNumber(op.zRange.maxZ)} m`
        : ''
      return `Polygon, ${op.mode === 'inside' ? 'keep' : 'remove'} inside, ${count} ${count === 1 ? 'vertex' : 'vertices'}${height}`
    }
  }
}

/** What the operation does to the points, in plain words. */
export function describeEffect(op: RecipeOp): string {
  switch (op.type) {
    case 'classFilter':
      return op.excludeOverlap
        ? 'Drops every other class and the overlap points'
        : 'Drops every other class'
    case 'box':
      return 'Keeps the points inside the box'
    case 'polygon':
      return op.mode === 'inside'
        ? 'Keeps the points inside the polygon'
        : 'Removes the points inside the polygon'
  }
}
