import { CLASSIFICATION_LEGEND } from '@/features/viewer/classificationLegend'

export interface ClassOption {
  code: number
  label: string
  color: string
}

/** The class that LAS 1.2 files use for overlap; the build reads it from the `Overlap` dimension instead. */
export const OVERLAP_CLASS = 12

/** The standard ASPRS classes with the colours Potree draws them in (same data as the legend). */
export const CLASS_OPTIONS: readonly ClassOption[] = CLASSIFICATION_LEGEND.flatMap((entry) =>
  entry.code === null || entry.code === OVERLAP_CLASS
    ? []
    : [{ code: entry.code, label: entry.label, color: entry.color }],
)

export interface ClassPreset {
  id: string
  label: string
  classes: number[]
  /** A set that replaces the selection instead of being added to it. */
  exclusive?: boolean
}

export const CLASS_PRESETS: readonly ClassPreset[] = [
  { id: 'ground', label: 'Ground', classes: [2] },
  { id: 'water', label: 'Water', classes: [9] },
  { id: 'vegetation', label: 'Vegetation', classes: [3, 4, 5] },
  { id: 'buildings', label: 'Buildings', classes: [6] },
  {
    id: 'cloudcompare',
    label: 'CloudCompare keep set',
    classes: [2, 3, 4, 5, 6, 9],
    exclusive: true,
  },
]

/** True when every class of the preset is selected. */
export function isPresetActive(preset: ClassPreset, selected: readonly number[]): boolean {
  return preset.classes.every((code) => selected.includes(code))
}

/** Add or remove a preset's classes; an exclusive preset replaces the selection. */
export function togglePreset(preset: ClassPreset, selected: readonly number[]): number[] {
  if (preset.exclusive) return [...preset.classes]
  if (isPresetActive(preset, selected)) {
    return selected.filter((code) => !preset.classes.includes(code))
  }
  return [...new Set([...selected, ...preset.classes])].sort((a, b) => a - b)
}
