import { computed, reactive, ref, shallowRef } from 'vue'

import { annotationApi, type Annotation } from '@/features/annotations/api'
import { listExports, type ExportRecord } from '@/features/exports/api'
import { createHttpMapApi } from '@/features/map/api'
import { parseMapAnnotations, type MapAnnotation } from '@/features/map/overlays/shapes'
import type { FootprintFeature } from '@/features/map/types'
import { listProjects, type Project } from '@/features/projects/api'
import { describeApiError } from '@/shared/apiErrors'

/** One colour per project, so overlapping projects (two Kiama surveys) can be told apart. */
export const PROJECT_COLORS = [
  '#f2c94c',
  '#56ccf2',
  '#bb6bd9',
  '#6fcf97',
  '#f2994a',
  '#eb5757',
  '#2dd4bf',
  '#a3e635',
]

export interface WorkspaceProject {
  project: Project
  color: string
  features: FootprintFeature[]
  annotations: MapAnnotation[]
  /** The same annotations as the API gives them, for the shared pin markers. */
  rawAnnotations: Annotation[]
}

const HIDDEN_KEY = 'pce.map.hiddenProjects'

function readHidden(): Set<string> {
  try {
    return new Set(JSON.parse(localStorage.getItem(HIDDEN_KEY) ?? '[]') as string[])
  } catch {
    return new Set()
  }
}

/**
 * Everything the map home shows: every project with its footprints and annotations, and the
 * exports. Which projects are visible is remembered per browser.
 */
export function useWorkspace() {
  const mapApi = createHttpMapApi()
  const projects = shallowRef<WorkspaceProject[]>([])
  const exports = shallowRef<ExportRecord[]>([])
  const loading = ref(false)
  const loaded = ref(false)
  const error = ref<string | null>(null)
  const hidden = reactive(readHidden())

  async function reload(): Promise<void> {
    loading.value = true
    try {
      const [list, exportList] = await Promise.all([listProjects(), listExports({})])
      // Stable colours: by creation order, not by the list's sort.
      const order = [...list].sort((a, b) =>
        (a.createdAt ?? a.id).localeCompare(b.createdAt ?? b.id),
      )
      projects.value = await Promise.all(
        list.map(async (project) => {
          const [collection, rawAnnotations] = await Promise.all([
            mapApi.getFootprints(project.id).catch(() => ({ features: [] as FootprintFeature[] })),
            annotationApi.list(project.id).catch(() => [] as Annotation[]),
          ])
          const annotations = parseMapAnnotations(rawAnnotations)
          const index = order.findIndex((p) => p.id === project.id)
          return {
            project,
            color: project.color ?? PROJECT_COLORS[index % PROJECT_COLORS.length]!,
            features: collection.features,
            annotations,
            rawAnnotations,
          }
        }),
      )
      exports.value = exportList
      error.value = null
      loaded.value = true
    } catch (caught) {
      error.value = describeApiError(caught)
    } finally {
      loading.value = false
    }
  }

  function setVisible(id: string, visible: boolean): void {
    if (visible) hidden.delete(id)
    else hidden.add(id)
    localStorage.setItem(HIDDEN_KEY, JSON.stringify([...hidden]))
  }
  const isVisible = (id: string) => !hidden.has(id)
  /** Show only this project, or everything again when it already is the only one. */
  function solo(id: string): void {
    const alone = projects.value.every((p) => (p.project.id === id) === isVisible(p.project.id))
    for (const p of projects.value) setVisible(p.project.id, alone || p.project.id === id)
  }

  /** Move a project in the list now; the caller saves the order. */
  function move(from: number, to: number): void {
    const list = [...projects.value]
    const [item] = list.splice(from, 1)
    if (!item) return
    list.splice(Math.max(0, Math.min(list.length, to)), 0, item)
    projects.value = list
  }

  const find = (id: string | null) => projects.value.find((p) => p.project.id === id) ?? null
  const visibleExports = computed(() => exports.value.filter((e) => isVisible(e.projectId)))

  return {
    projects,
    exports,
    visibleExports,
    loading,
    loaded,
    error,
    reload,
    isVisible,
    setVisible,
    solo,
    find,
    move,
  }
}

export type Workspace = ReturnType<typeof useWorkspace>
