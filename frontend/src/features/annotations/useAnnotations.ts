import {
  computed,
  getCurrentScope,
  onScopeDispose,
  ref,
  shallowRef,
  toValue,
  watch,
  type MaybeRefOrGetter,
} from 'vue'

import {
  annotationApi,
  type Annotation,
  type AnnotationApi,
  type AnnotationCreate,
  type AnnotationUpdate,
} from './api'
import { describeAnnotationError } from './errors'

/** What the editing dialog is open for: a new annotation at a map position, or an existing one. */
export type AnnotationEditor =
  { mode: 'create'; lon: number; lat: number } | { mode: 'edit'; annotation: Annotation }

/**
 * The annotations of one project and the selection, shared by the map markers, the side panel
 * and the dialogs. Writes go to the server first; the list changes only when they succeed.
 */
export function useAnnotations(
  projectId: MaybeRefOrGetter<string>,
  api: AnnotationApi = annotationApi,
) {
  const items = shallowRef<Annotation[]>([])
  const loaded = ref(false)
  const loading = ref(false)
  const error = ref<string | null>(null)
  const selectedId = ref<string | null>(null)
  const editor = shallowRef<AnnotationEditor | null>(null)
  const deleteTarget = shallowRef<Annotation | null>(null)
  /** Bumped when something asks the map to fly to the selection (a click in a list). */
  const focusRequest = ref(0)

  let controller: AbortController | null = null

  async function reload(): Promise<void> {
    controller?.abort()
    const current = new AbortController()
    controller = current
    if (!toValue(projectId)) {
      items.value = []
      selectedId.value = null
      return
    }
    loading.value = true
    try {
      items.value = await api.list(toValue(projectId), current.signal)
      loaded.value = true
      error.value = null
      if (selectedId.value && !find(selectedId.value)) selectedId.value = null
    } catch (failure) {
      if (current.signal.aborted) return
      error.value = describeAnnotationError(failure)
    } finally {
      if (controller === current) loading.value = false
    }
  }

  function find(id: string): Annotation | undefined {
    return items.value.find((annotation) => annotation.id === id)
  }

  const selected = computed(() => (selectedId.value ? (find(selectedId.value) ?? null) : null))

  function select(id: string | null, options: { focus?: boolean } = {}): void {
    selectedId.value = id
    if (id && options.focus) focusRequest.value += 1
  }

  async function create(input: AnnotationCreate): Promise<Annotation> {
    const created = await api.create(toValue(projectId), input)
    items.value = [...items.value, created]
    selectedId.value = created.id
    return created
  }

  async function update(id: string, patch: AnnotationUpdate): Promise<Annotation> {
    const updated = await api.update(id, patch)
    items.value = items.value.map((annotation) => (annotation.id === id ? updated : annotation))
    return updated
  }

  async function remove(id: string): Promise<void> {
    await api.remove(id)
    items.value = items.value.filter((annotation) => annotation.id !== id)
    if (selectedId.value === id) selectedId.value = null
  }

  function startCreate(lon: number, lat: number): void {
    editor.value = { mode: 'create', lon, lat }
  }

  function startEdit(id: string): void {
    const annotation = find(id)
    if (annotation) editor.value = { mode: 'edit', annotation }
  }

  function askDelete(id: string): void {
    deleteTarget.value = find(id) ?? null
  }

  function closeDialogs(): void {
    editor.value = null
    deleteTarget.value = null
  }

  watch(
    () => toValue(projectId),
    () => {
      items.value = []
      loaded.value = false
      selectedId.value = null
      closeDialogs()
      void reload()
    },
    { immediate: true },
  )

  if (getCurrentScope()) onScopeDispose(() => controller?.abort())

  return {
    items,
    loaded,
    loading,
    error,
    selectedId,
    selected,
    editor,
    deleteTarget,
    focusRequest,
    reload,
    select,
    create,
    update,
    remove,
    startCreate,
    startEdit,
    askDelete,
    closeDialogs,
  }
}

export type AnnotationStore = ReturnType<typeof useAnnotations>
