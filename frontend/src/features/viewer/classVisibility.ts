// Which classes the 3D view draws. Display only: nothing here changes the site, its recipe or
// an export. Potree 1.8.2 hides a class through the alpha of its entry in the classification
// lookup texture, and its vertex shader drops points of such a class in every colour mode
// (`doClipping` reads the texture whatever `activeAttributeName` is), so hidden classes stay
// hidden in elevation and intensity colours too, and cannot be picked.

import {
  CLASSIFICATION_LEGEND,
  STANDARD_CLASS_CODES,
  potreeClassAlpha,
  potreeClassColor,
} from './classificationLegend'

export interface ClassVisibility {
  /** Standard classes (0 to 18) that are not drawn. */
  hidden: number[]
  /** Hide every code above 18 (reserved and user-defined classes) as well. */
  hideOthers: boolean
}

/** A row of the class list: a standard class code, or every other code at once. */
export type ClassKey = number | 'others'

export const ALL_CLASSES_VISIBLE: Readonly<ClassVisibility> = Object.freeze({
  hidden: [],
  hideOthers: false,
})

export function allVisible(): ClassVisibility {
  return { hidden: [], hideOthers: false }
}

const STANDARD = new Set(STANDARD_CLASS_CODES)

export function isStandardClass(code: number): boolean {
  return STANDARD.has(code)
}

/** Sorted, without duplicates or codes outside the standard list. */
function normalizeHidden(codes: Iterable<number>): number[] {
  return [...new Set(codes)].filter(isStandardClass).sort((a, b) => a - b)
}

export function isClassVisible(visibility: ClassVisibility, code: number): boolean {
  return isStandardClass(code) ? !visibility.hidden.includes(code) : !visibility.hideOthers
}

export function isKeyVisible(visibility: ClassVisibility, key: ClassKey): boolean {
  return key === 'others' ? !visibility.hideOthers : isClassVisible(visibility, key)
}

export function isAllVisible(visibility: ClassVisibility): boolean {
  return visibility.hidden.length === 0 && !visibility.hideOthers
}

export function toggleClass(visibility: ClassVisibility, key: ClassKey): ClassVisibility {
  if (key === 'others')
    return { hidden: [...visibility.hidden], hideOthers: !visibility.hideOthers }
  const hidden = visibility.hidden.includes(key)
    ? visibility.hidden.filter((code) => code !== key)
    : [...visibility.hidden, key]
  return { hidden: normalizeHidden(hidden), hideOthers: visibility.hideOthers }
}

/** Show only the classes in `visible` (standard codes; `others` for the codes above 18). */
export function showOnly(visible: readonly ClassKey[]): ClassVisibility {
  return {
    hidden: STANDARD_CLASS_CODES.filter((code) => !visible.includes(code)),
    hideOthers: !visible.includes('others'),
  }
}

/**
 * Show only `key`. Soloing the class that is already the only one shown brings every class
 * back, so the same gesture undoes it.
 */
export function soloClass(visibility: ClassVisibility, key: ClassKey): ClassVisibility {
  const solo = showOnly([key])
  const same =
    solo.hideOthers === visibility.hideOthers &&
    solo.hidden.join() === normalizeHidden(visibility.hidden).join()
  return same ? allVisible() : solo
}

export function invertClasses(visibility: ClassVisibility): ClassVisibility {
  return {
    hidden: STANDARD_CLASS_CODES.filter((code) => !visibility.hidden.includes(code)),
    hideOthers: !visibility.hideOthers,
  }
}

export interface ClassViewPreset {
  id: string
  label: string
  /** The classes the preset shows; `null` shows everything. */
  visible: readonly ClassKey[] | null
}

export const CLASS_VIEW_PRESETS: readonly ClassViewPreset[] = [
  { id: 'all', label: 'All', visible: null },
  { id: 'none', label: 'None', visible: [] },
  { id: 'ground', label: 'Ground only', visible: [2] },
  { id: 'ground-water', label: 'Ground + water', visible: [2, 9] },
  { id: 'vegetation', label: 'Vegetation', visible: [3, 4, 5] },
  { id: 'buildings', label: 'Buildings', visible: [6] },
  { id: 'cloudcompare', label: 'CloudCompare keep set', visible: [2, 3, 4, 5, 6, 9] },
]

export function applyClassPreset(preset: ClassViewPreset): ClassVisibility {
  return preset.visible ? showOnly(preset.visible) : allVisible()
}

/** The preset that gives exactly this visibility, if any. */
export function matchingPreset(visibility: ClassVisibility): ClassViewPreset | null {
  const key = (value: ClassVisibility) =>
    `${normalizeHidden(value.hidden).join()}|${value.hideOthers}`
  return (
    CLASS_VIEW_PRESETS.find((preset) => key(applyClassPreset(preset)) === key(visibility)) ?? null
  )
}

/**
 * How many of `codes` are hidden. With the codes present in the data this counts what the
 * filter really removes from the view.
 */
export function hiddenCount(visibility: ClassVisibility, codes: readonly number[]): number {
  return codes.filter((code) => !isClassVisible(visibility, code)).length
}

export interface PotreeClassEntry {
  visible: boolean
  name: string
  color: [number, number, number, number]
}

/**
 * The classification scheme for `viewer.setClassifications`, with an entry for every code from
 * 0 to 255. Potree looks a missing code up as `code % 32` and then `DEFAULT`, so leaving codes
 * out would tie class 44 to class 12; listing all of them keeps every code independent. The
 * colours are Potree's own `ClassificationScheme.DEFAULT`.
 */
export function classificationScheme(
  visibility: ClassVisibility,
): Record<string, PotreeClassEntry> {
  const scheme: Record<string, PotreeClassEntry> = {}
  for (let code = 0; code <= 255; code++) {
    const [r, g, b] = potreeClassColor(code)
    scheme[code] = {
      visible: isClassVisible(visibility, code),
      name: String(code),
      color: [r, g, b, potreeClassAlpha(code)],
    }
  }
  scheme.DEFAULT = {
    visible: !visibility.hideOthers,
    name: 'default',
    color: [...potreeClassColor(-1), potreeClassAlpha(-1)],
  }
  return scheme
}

/** Points per class code. */
export type ClassCounts = Record<number, number>

/**
 * The classification histogram that PotreeConverter 2 writes into `metadata.json` (Potree
 * itself drops it when it parses the attributes), or null when the file has none.
 */
export function classCountsFromMetadata(metadata: unknown): ClassCounts | null {
  const attributes = (metadata as { attributes?: unknown })?.attributes
  if (!Array.isArray(attributes)) return null
  const histogram = (
    attributes.find((item) => (item as { name?: unknown })?.name === 'classification') as
      { histogram?: unknown } | undefined
  )?.histogram
  if (!Array.isArray(histogram)) return null
  const counts: ClassCounts = {}
  histogram.forEach((count, code) => {
    if (typeof count === 'number' && count > 0) counts[code] = count
  })
  return counts
}

export function presentClasses(counts: ClassCounts | null): number[] | null {
  if (!counts) return null
  return Object.keys(counts)
    .map(Number)
    .filter((code) => counts[code]! > 0)
    .sort((a, b) => a - b)
}

export interface ClassRow {
  key: ClassKey
  /** Null for the row of every code above 18. */
  code: number | null
  label: string
  color: string
  /** Points in the current build, null when unknown. */
  count: number | null
}

function row(entry: (typeof CLASSIFICATION_LEGEND)[number], counts: ClassCounts | null): ClassRow {
  const key: ClassKey = entry.code ?? 'others'
  let count: number | null = null
  if (counts) {
    count =
      entry.code === null
        ? Object.entries(counts).reduce(
            (sum, [code, value]) => (isStandardClass(Number(code)) ? sum : sum + value),
            0,
          )
        : (counts[entry.code] ?? 0)
  }
  return {
    key,
    code: entry.code,
    label: entry.label,
    color: entry.color,
    count,
  }
}

/**
 * The rows of a class list: the classes in the build first (with their point counts), the rest
 * of the standard classes after. Without counts every row is in `present`.
 */
export function classRows(counts: ClassCounts | null): { present: ClassRow[]; more: ClassRow[] } {
  const rows = CLASSIFICATION_LEGEND.map((entry) => row(entry, counts))
  if (!counts) return { present: rows, more: [] }
  return {
    present: rows.filter((item) => item.count! > 0),
    more: rows.filter((item) => item.count === 0),
  }
}

/** Read the class histogram of a Potree 2 octree; null when it cannot be read. */
export async function fetchClassCounts(metadataUrl: string): Promise<ClassCounts | null> {
  try {
    const response = await fetch(metadataUrl)
    if (!response?.ok) return null
    return classCountsFromMetadata(await response.json())
  } catch {
    return null
  }
}
