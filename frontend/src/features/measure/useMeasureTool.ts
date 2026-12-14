import { computed, ref, shallowRef } from 'vue'

import type { PickedAttributes } from '@/features/viewer/pickingService'

import { measurePolygon, measurePolyline } from './geometry'
import type { Vec3 } from './measurement'

export type MeasureMode = 'point' | 'distance' | 'area'

export interface MeasureVertex extends Vec3 {
  attributes?: PickedAttributes
}

/** The server takes at most 1000 vertices per line or polygon. */
export const MAX_MEASURE_VERTICES = 1000

const MINIMUM: Record<MeasureMode, number> = { point: 1, distance: 2, area: 3 }

/**
 * The Measure tool of the 3D editor, CloudCompare style. Nothing here touches the viewer: the
 * scene component feeds picks in and draws the state.
 *
 * - point: each pick replaces the point (coordinates and LAS attributes).
 * - distance: picks add vertices of a polyline; `finish` (Enter, double click) ends it.
 * - area: picks add vertices of a closed ring; `finish` (Enter, double click, a click on the
 *   first vertex) ends it.
 *
 * After `finish` the result stays until the next pick, which starts a new measurement.
 * `undo` (Backspace) removes the last vertex, `escape` drops the measurement in progress and,
 * when there is none, turns the tool off. Turning it off forgets everything.
 */
export function useMeasureTool(initialMode: MeasureMode = 'distance') {
  const active = ref(false)
  const mode = ref<MeasureMode>(initialMode)
  const vertices = shallowRef<MeasureVertex[]>([])
  const finished = ref(false)

  const canFinish = computed(
    () => mode.value !== 'point' && !finished.value && vertices.value.length >= MINIMUM[mode.value],
  )
  const point = computed(() => (mode.value === 'point' ? (vertices.value[0] ?? null) : null))
  const polyline = computed(() =>
    mode.value === 'distance' && vertices.value.length >= 2
      ? measurePolyline(vertices.value)
      : null,
  )
  const polygon = computed(() =>
    mode.value === 'area' && vertices.value.length >= 3 ? measurePolygon(vertices.value) : null,
  )
  /** A finished measurement the server would accept. */
  const savable = computed(() => {
    if (!finished.value) return false
    if (mode.value === 'area') return !!polygon.value && !polygon.value.selfIntersecting
    return vertices.value.length >= MINIMUM[mode.value]
  })

  function clear(): void {
    vertices.value = []
    finished.value = false
  }

  function start(next?: MeasureMode): void {
    if (next && next !== mode.value) setMode(next)
    active.value = true
  }

  function stop(): void {
    active.value = false
    clear()
  }

  function setMode(next: MeasureMode): void {
    if (next === mode.value) return
    mode.value = next
    clear()
  }

  function add(picked: MeasureVertex): boolean {
    if (!active.value || ![picked.x, picked.y, picked.z].every(Number.isFinite)) return false
    const vertex: MeasureVertex = { x: picked.x, y: picked.y, z: picked.z }
    if (picked.attributes) vertex.attributes = { ...picked.attributes }
    if (mode.value === 'point') {
      vertices.value = [vertex]
      finished.value = true
      return true
    }
    if (finished.value) {
      vertices.value = [vertex]
      finished.value = false
      return true
    }
    const last = vertices.value[vertices.value.length - 1]
    if (last && last.x === vertex.x && last.y === vertex.y && last.z === vertex.z) return false
    if (vertices.value.length >= MAX_MEASURE_VERTICES) return false
    vertices.value = [...vertices.value, vertex]
    return true
  }

  function undo(): void {
    if (vertices.value.length === 0) return
    finished.value = false
    vertices.value = vertices.value.slice(0, -1)
    if (mode.value === 'point') clear()
  }

  function finish(): boolean {
    if (!canFinish.value) return false
    finished.value = true
    return true
  }

  /** Esc: drop the measurement, or turn the tool off when there is none. */
  function escape(): 'cleared' | 'stopped' {
    if (vertices.value.length > 0) {
      clear()
      return 'cleared'
    }
    stop()
    return 'stopped'
  }

  return {
    active,
    mode,
    vertices,
    finished,
    canFinish,
    point,
    polyline,
    polygon,
    savable,
    start,
    stop,
    setMode,
    add,
    undo,
    finish,
    escape,
    clear,
  }
}

export type MeasureTool = ReturnType<typeof useMeasureTool>
