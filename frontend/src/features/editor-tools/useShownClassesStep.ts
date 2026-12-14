import { computed, toValue, type MaybeRefOrGetter } from 'vue'

import {
  presentClasses,
  type ClassCounts,
  type ClassVisibility,
} from '@/features/viewer/classVisibility'

import { sameClassFilter, shownClassesToFilter } from './classFilterBridge'
import { findOp, upsertClassFilter, type ClassFilterOp } from './recipe'
import { useRecipe } from './useRecipe'

export interface ShownClassesInput {
  visibility: ClassVisibility
  counts: ClassCounts | null
  overlapAsClass12: boolean
}

/** The classFilter op that keeps what the 3D view shows, against the site's shared recipe store. */
export function useShownClassesStep(
  siteId: MaybeRefOrGetter<string>,
  input: MaybeRefOrGetter<ShownClassesInput>,
) {
  const recipe = useRecipe(siteId)
  const currentFilter = computed<ClassFilterOp | null>(() => {
    const op = recipe.recipe.value.ops[findOp(recipe.recipe.value, 'classFilter')]
    return op?.type === 'classFilter' ? op : null
  })
  const step = computed(() => {
    const { visibility, counts, overlapAsClass12 } = toValue(input)
    return shownClassesToFilter(visibility, {
      present: presentClasses(counts),
      overlapAsClass12,
      current: currentFilter.value,
    })
  })
  const alreadyApplied = computed(() => sameClassFilter(step.value.op, currentFilter.value))

  /** Write the op into the recipe; false when there is nothing to write or the save was refused. */
  function apply(): boolean {
    const op = step.value.op
    if (!op || alreadyApplied.value) return false
    return recipe.update((current) => upsertClassFilter(current, op))
  }

  return { recipe, currentFilter, step, alreadyApplied, apply }
}
