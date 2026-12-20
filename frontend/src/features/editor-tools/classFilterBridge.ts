// "Apply as recipe step": turn what the 3D view shows (a display-only class visibility) into the
// classFilter op of the recipe, so the next build keeps exactly what is on screen.
//
// The keep list is built from the classes present in the current build (the octree's
// histogram): a class that an earlier filter already dropped is not on screen, so it stays out.
//
// Overlap: in LAS point formats 0 to 5 (LAS 1.2/1.3; PotreeConverter writes no
// `classification flags` attribute for them) overlap points carry class 12. PDAL reads them as
// Classification 0 with the Overlap flag and the build writes them back as 12, so
// `Classification[12:12]` keeps nothing (docs/ARCHITECTURE.md, recipes). Therefore:
//   - Overlap (12) hidden, or not in this build: drop it with `excludeOverlap: true`, and 12 is
//     not put in the keep list.
//   - Overlap (12) shown: keep class 0 instead, which is how PDAL sees those points; points
//     that were never classified (0) are then kept too, which the notes say when 0 is present
//     and hidden.
// In point formats 6 to 10 (LAS 1.4) overlap is a flag, class 12 is an ordinary code, and the
// view cannot show the flag, so `excludeOverlap` stays what the recipe already had.

import { isClassVisible, type ClassVisibility } from '@/features/viewer/classVisibility'
import { STANDARD_CLASS_CODES } from '@/features/viewer/classificationLegend'

import { OVERLAP_CLASS } from './classes'
import { formatClassList, type ClassFilterOp } from './recipe'

export interface ShownClassesContext {
  /** Class codes in the current build, or null when the octree has no histogram. */
  present: readonly number[] | null
  /** True for LAS point formats 0 to 5, where overlap points are class 12. */
  overlapAsClass12: boolean
  /** The classFilter op the recipe has now, if any. */
  current: ClassFilterOp | null
}

export interface ShownClassesStep {
  /** The op to apply, or null when nothing that is in the site is shown. */
  op: ClassFilterOp | null
  /** Things the person should know about the op, as sentences. */
  notes: string[]
}

/** True for data whose overlap points are class 12 (no `classification flags` attribute). */
export function overlapIsClass12(attributeNames: readonly string[]): boolean {
  return !attributeNames.includes('classification flags')
}

export function shownClassesToFilter(
  visibility: ClassVisibility,
  context: ShownClassesContext,
): ShownClassesStep {
  const notes: string[] = []
  const candidates = context.present ?? STANDARD_CLASS_CODES
  if (!context.present) {
    notes.push(
      'This build does not list its classes, so the step uses the standard classes 0 to 18.',
    )
  }
  const shown = candidates.filter((code) => isClassVisible(visibility, code))
  let keep = shown
  let excludeOverlap = context.current?.excludeOverlap ?? false

  if (context.overlapAsClass12) {
    const overlapInData = !context.present || context.present.includes(OVERLAP_CLASS)
    const overlapShown = overlapInData && isClassVisible(visibility, OVERLAP_CLASS)
    keep = shown.filter((code) => code !== OVERLAP_CLASS)
    excludeOverlap = !overlapShown
    if (overlapShown) {
      if (!keep.includes(0)) {
        keep = [0, ...keep]
        if (context.present?.includes(0)) {
          notes.push(
            'Overlap (12) is shown, so class 0 is kept as well: PDAL reads LAS 1.2 overlap points as class 0. Points never classified (0) stay in too.',
          )
        } else {
          notes.push(
            'Overlap (12) is shown, so the step keeps class 0: PDAL reads LAS 1.2 overlap points as class 0 with the overlap flag.',
          )
        }
      }
    } else if (!overlapInData) {
      notes.push('There are no overlap points (12) in this build; they stay out.')
    }
  } else if (excludeOverlap) {
    notes.push('The overlap flag (LAS 1.4) is not shown in the view; the step keeps excluding it.')
  }

  keep = [...new Set(keep)].sort((a, b) => a - b)
  if (keep.length === 0) return { op: null, notes: [] }
  return { op: { type: 'classFilter', keep, excludeOverlap }, notes }
}

/** True when the recipe's filter already does what `op` does. */
export function sameClassFilter(a: ClassFilterOp | null, b: ClassFilterOp | null): boolean {
  if (!a || !b) return a === b
  return (
    a.excludeOverlap === b.excludeOverlap && formatClassList(a.keep) === formatClassList(b.keep)
  )
}
