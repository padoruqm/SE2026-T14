import { pickPoint, type PickingPotree, type PickingViewer } from '@/features/viewer/pickingService'

import { intersectHorizontalPlane } from './polygonDraft'
import type { PotreeNamespace, PotreeViewerLike, Vec3Like } from './potree'

type Picker = Pick<PotreeNamespace, 'Utils'>

/**
 * The world point under a canvas position: the point cloud point there (the picking service's
 * small snap window), or else the spot on the horizontal plane at `fallbackZ` (sparse clouds
 * have gaps between points). Clicks themselves come from the viewer's picking service.
 */
export function pickWorldPoint(
  viewer: PotreeViewerLike,
  potree: Picker,
  mouse: { x: number; y: number },
  fallbackZ: number | null,
): Vec3Like | null {
  const hit = pickPoint(
    viewer as unknown as PickingViewer,
    potree as unknown as PickingPotree,
    mouse,
  )
  if (hit) return { x: hit.x, y: hit.y, z: hit.z }
  if (fallbackZ === null) return null
  const camera = viewer.scene.getActiveCamera()
  const canvas = viewer.renderer.domElement
  const ray = potree.Utils.mouseToRay(mouse, camera, canvas.clientWidth, canvas.clientHeight)
  return intersectHorizontalPlane(ray, fallbackZ)
}
