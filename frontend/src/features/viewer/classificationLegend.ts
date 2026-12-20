export interface ClassificationLegendEntry {
  /** `null` for the row that stands for every class not listed. */
  code: number | null
  label: string
  /** The colour Potree draws for this class, as a CSS hex value. */
  color: string
}

export type Rgb = readonly [number, number, number]

// Copied from Potree 1.8.2 `ClassificationScheme.DEFAULT`, which the points are drawn with.
// Classes missing here (10, 11, 17, ...) are drawn in its `DEFAULT` colour.
const POTREE_COLORS: Record<number, Rgb> = {
  0: [0.5, 0.5, 0.5],
  1: [0.5, 0.5, 0.5],
  2: [0.63, 0.32, 0.18],
  3: [0.0, 1.0, 0.0],
  4: [0.0, 0.8, 0.0],
  5: [0.0, 0.6, 0.0],
  6: [1.0, 0.66, 0.0],
  7: [1.0, 0.0, 1.0],
  8: [1.0, 0.0, 0.0],
  9: [0.0, 0.0, 1.0],
  12: [1.0, 1.0, 0.0],
}
const POTREE_FALLBACK_COLOR: Rgb = [0.3, 0.6, 0.6]

// Potree turns each channel into a byte by truncating, so the swatches do the same.
function toHex([r, g, b]: Rgb): string {
  return `#${[r, g, b]
    .map((c) =>
      Math.trunc(255 * c)
        .toString(16)
        .padStart(2, '0'),
    )
    .join('')}`
}

const CLASSES: readonly [number, string][] = [
  [0, 'Never classified'],
  [1, 'Unclassified'],
  [2, 'Ground'],
  [3, 'Low vegetation'],
  [4, 'Medium vegetation'],
  [5, 'High vegetation'],
  [6, 'Building'],
  [7, 'Low point (noise)'],
  [8, 'Key-point (reserved)'],
  [9, 'Water'],
  [10, 'Rail'],
  [11, 'Road surface'],
  [12, 'Overlap'],
  [13, 'Wire guard (shield)'],
  [14, 'Wire conductor (phase)'],
  [15, 'Transmission tower'],
  [16, 'Wire-structure connector'],
  [17, 'Bridge deck'],
  [18, 'High noise'],
]

/** The ASPRS standard classes (LAS 1.4 R15 Table 17); 19 and up are reserved or user defined. */
export const STANDARD_CLASS_CODES: readonly number[] = CLASSES.map(([code]) => code)

/** The colour Potree draws `code` in, as fractions; classes it has no colour for get its default. */
export function potreeClassColor(code: number): Rgb {
  return POTREE_COLORS[code] ?? POTREE_FALLBACK_COLOR
}

/** Potree's default colour has an alpha of 0.5, its class colours 1 (any alpha above 0 draws). */
export function potreeClassAlpha(code: number): number {
  return code in POTREE_COLORS ? 1 : 0.5
}

// Every standard class is listed; the legend puts the classes a site really contains first.
export const CLASSIFICATION_LEGEND: readonly ClassificationLegendEntry[] = [
  ...CLASSES.map(([code, label]) => ({
    code,
    label,
    color: toHex(POTREE_COLORS[code] ?? POTREE_FALLBACK_COLOR),
  })),
  { code: null, label: 'Other classes', color: toHex(POTREE_FALLBACK_COLOR) },
]
