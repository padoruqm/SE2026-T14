import { onBeforeUnmount, shallowRef, watch, type Ref } from 'vue'

import {
  firstPointCloud,
  onViewerUpdate,
  pointCloudBounds,
  type DataBounds,
  type PointCloudLike,
  type PotreeViewerLike,
} from './potree'

/**
 * The first point cloud of the viewer and its bounds, once it has loaded. The cloud
 * arrives after the viewer and Potree's scene is not reactive, so this waits for the
 * viewer's update events.
 */
export function useViewerCloud(viewer: Readonly<Ref<PotreeViewerLike | null>>) {
  const cloud = shallowRef<PointCloudLike | null>(null)
  const bounds = shallowRef<DataBounds | null>(null)
  let stop: (() => void) | null = null

  function adopt(current: PotreeViewerLike): boolean {
    const loaded = firstPointCloud(current)
    const extent = loaded && pointCloudBounds(loaded)
    if (!loaded || !extent) return false
    cloud.value = loaded
    bounds.value = extent
    return true
  }

  function follow(current: PotreeViewerLike | null): void {
    stop?.()
    stop = null
    cloud.value = null
    bounds.value = null
    if (!current || adopt(current)) return
    stop = onViewerUpdate(current, () => {
      if (!adopt(current)) return
      stop?.()
      stop = null
    })
  }

  watch(viewer, follow, { immediate: true })
  onBeforeUnmount(() => stop?.())
  return { cloud, bounds }
}
