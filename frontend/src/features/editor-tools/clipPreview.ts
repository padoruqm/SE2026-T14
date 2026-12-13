// Live clipping in the 3D view, before the recipe step is added and long before a rebuild:
// the box of the Cut tab and the polygon of the Polygon tab hide the points they would drop.
//
// Box: Potree's own clip volumes (`volume.clip` and the viewer's clip task).
// Polygon: Potree clips with polygons seen through a camera, at most 8 vertices each. The
// polygon is cut into triangles, each seen from straight above by an orthographic camera, so
// a point is "inside" when it is inside any triangle in plan view (its height is not tested).

import type { BoxVolumeLike, PotreeNamespace, PotreeViewerLike } from './potree'

type XY = [number, number]

interface ClipCameraLike {
  position: { set(x: number, y: number, z: number): unknown }
  rotation: { set(x: number, y: number, z: number): unknown }
  left: number
  right: number
  top: number
  bottom: number
  near: number
  far: number
  clone(): ClipCameraLike
  updateMatrixWorld(force?: boolean): void
  updateProjectionMatrix(): void
}

interface ClipPolygonLike {
  markers: { position: { x: number; y: number; z: number } }[]
  initialized: boolean
}

interface ClipScene {
  cameraO?: ClipCameraLike
  addPolygonClipVolume?(volume: ClipPolygonLike): void
  removePolygonClipVolume?(volume: ClipPolygonLike): void
}

type PotreeWithClip = PotreeNamespace & {
  PolygonClipVolume?: new (camera: ClipCameraLike) => ClipPolygonLike
}

function clipTasks(potree: PotreeNamespace) {
  return potree.ClipTask ?? { NONE: 0, HIGHLIGHT: 1, SHOW_INSIDE: 2, SHOW_OUTSIDE: 3 }
}

/** Show only what is inside the box (on), or stop clipping with it (off). */
export function clipToBox(
  viewer: PotreeViewerLike,
  potree: PotreeNamespace,
  volume: BoxVolumeLike,
  on: boolean,
): void {
  volume.clip = on
  const tasks = clipTasks(potree)
  viewer.setClipTask?.(on ? tasks.SHOW_INSIDE : tasks.HIGHLIGHT)
}

/** Ear clipping: the triangles of a simple polygon (either winding). */
export function triangulate(points: readonly XY[]): [XY, XY, XY][] {
  const area = points.reduce((sum, [x1, y1], i) => {
    const [x2, y2] = points[(i + 1) % points.length]!
    return sum + x1 * y2 - x2 * y1
  }, 0)
  const ring = area >= 0 ? [...points] : [...points].reverse()
  const cross = (a: XY, b: XY, c: XY) =>
    (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
  const inside = (p: XY, a: XY, b: XY, c: XY) =>
    cross(a, b, p) >= 0 && cross(b, c, p) >= 0 && cross(c, a, p) >= 0
  const triangles: [XY, XY, XY][] = []
  let guard = ring.length * ring.length
  while (ring.length > 3 && guard-- > 0) {
    let cut = false
    for (let i = 0; i < ring.length; i++) {
      const a = ring[(i + ring.length - 1) % ring.length]!
      const b = ring[i]!
      const c = ring[(i + 1) % ring.length]!
      if (cross(a, b, c) <= 0) continue
      if (ring.some((p) => p !== a && p !== b && p !== c && inside(p, a, b, c))) continue
      triangles.push([a, b, c])
      ring.splice(i, 1)
      cut = true
      break
    }
    if (!cut) break
  }
  if (ring.length === 3) triangles.push([ring[0]!, ring[1]!, ring[2]!])
  return triangles
}

/**
 * Hide what the polygon drops: with `keep: 'inside'` the points outside it, with 'outside'
 * the points inside it. Returns a function that removes the clipping again.
 */
export function clipToPolygon(
  viewer: PotreeViewerLike,
  potree: PotreeNamespace,
  polygon: readonly XY[],
  keep: 'inside' | 'outside',
): () => void {
  const scene = viewer.scene as unknown as ClipScene
  const Volume = (potree as PotreeWithClip).PolygonClipVolume
  if (!Volume || !scene.cameraO || !scene.addPolygonClipVolume || polygon.length < 3)
    return () => {}
  const xs = polygon.map((p) => p[0])
  const ys = polygon.map((p) => p[1])
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2
  const cy = (Math.min(...ys) + Math.max(...ys)) / 2
  const half =
    Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) / 2 + 1
  // Looking straight down at the polygon's middle: x and y map to the clip square linearly.
  const camera = scene.cameraO.clone()
  camera.left = -half
  camera.right = half
  camera.top = half
  camera.bottom = -half
  camera.near = -1e6
  camera.far = 1e6
  camera.position.set(cx, cy, 0)
  camera.rotation.set(0, 0, 0)
  camera.updateMatrixWorld(true)
  camera.updateProjectionMatrix()
  const volumes = triangulate(polygon).map((triangle) => {
    const volume = new Volume(camera)
    volume.markers = triangle.map(([x, y]) => ({
      position: { x: (x - cx) / half, y: (y - cy) / half, z: 0 },
    }))
    volume.initialized = true
    scene.addPolygonClipVolume!(volume)
    return volume
  })
  const tasks = clipTasks(potree)
  viewer.setClipTask?.(keep === 'inside' ? tasks.SHOW_INSIDE : tasks.SHOW_OUTSIDE)
  return () => {
    for (const volume of volumes) scene.removePolygonClipVolume?.(volume)
    viewer.setClipTask?.(tasks.HIGHLIGHT)
  }
}
