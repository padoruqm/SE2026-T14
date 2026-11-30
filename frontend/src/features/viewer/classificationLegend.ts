export interface ClassificationLegendEntry {
  /** `null` for the row that stands for every class not listed. */
  code: number | null
  label: string
  /** The colour Potree draws for this class, as a CSS hex value. */
  color: string
}

type Rgb = readonly [number, number, number]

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
  [12, 'Overlap (reserved)'],
  [17, 'Bridge deck'],
  [18, 'High noise'],
]

// The metadata does not say which classes a file really contains, so every standard class is listed.
export const CLASSIFICATION_LEGEND: readonly ClassificationLegendEntry[] = [
  ...CLASSES.map(([code, label]) => ({
    code,
    label,
    color: toHex(POTREE_COLORS[code] ?? POTREE_FALLBACK_COLOR),
  })),
  { code: null, label: 'Other classes', color: toHex(POTREE_FALLBACK_COLOR) },
]
