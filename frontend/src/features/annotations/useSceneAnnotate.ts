import { ref, shallowRef } from 'vue'

import type { Vec3 } from '@/features/measure'

import type { Annotation } from './api'
import { annotationErrorField, describeAnnotationError, type AnnotationField } from './errors'
import type { DraftValues } from './form'
import { pickedAnnotationInput, type PickedPoint } from './scene'
import type { AnnotationStore } from './useAnnotations'

/**
 * Adding an annotation in the 3D view: `start` arms the tool, the next pick on the cloud fills
 * `pending` (and disarms it, one placement per use as on the map), `submit` sends the form with
 * the picked x, y, z in the site's CRS. `cancel` drops both.
 */
export function useSceneAnnotate(store: Pick<AnnotationStore, 'create'>) {
  const adding = ref(false)
  const pending = shallowRef<PickedPoint | null>(null)
  const busy = ref(false)
  const error = ref<string | null>(null)
  const errorField = ref<AnnotationField | null>(null)

  function start(): void {
    pending.value = null
    adding.value = true
  }

  function cancel(): void {
    adding.value = false
    if (!busy.value) pending.value = null
  }

  /** A point of the cloud was picked; ignored unless the tool is armed. */
  function pick(point: Vec3, site: { id: string; crs: string }): boolean {
    if (!adding.value) return false
    adding.value = false
    error.value = null
    errorField.value = null
    pending.value = { x: point.x, y: point.y, z: point.z, crs: site.crs, siteId: site.id }
    return true
  }

  async function submit(values: DraftValues): Promise<Annotation | null> {
    const point = pending.value
    if (!point || busy.value) return null
    busy.value = true
    error.value = null
    errorField.value = null
    try {
      const created = await store.create(pickedAnnotationInput(point, values))
      pending.value = null
      return created
    } catch (failure) {
      error.value = describeAnnotationError(failure)
      errorField.value = annotationErrorField(failure)
      return null
    } finally {
      busy.value = false
    }
  }

  return { adding, pending, busy, error, errorField, start, cancel, pick, submit }
}

export type SceneAnnotate = ReturnType<typeof useSceneAnnotate>
