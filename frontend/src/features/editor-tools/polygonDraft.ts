import type { PolygonMode, PolygonOp } from './recipe'
import type { RayLike, Vec3Like } from './potree'

/** A polygon being drawn over the cloud. Each vertex keeps the height it was picked at, for the overlay. */
export interface PolygonDraft {
  vertices: Vec3Like[]
  closed: boolean
}

export const MIN_DRAFT_VERTICES = 3
/** A click this close (in pixels) to the first vertex closes the polygon. */
export const CLOSE_RADIUS_PX = 12

export function emptyDraft(): PolygonDraft {
  return { vertices: [], closed: false }
}

export function addVertex(draft: PolygonDraft, vertex: Vec3Like): PolygonDraft {
  if (draft.closed) return draft
  return { ...draft, vertices: [...draft.vertices, { x: vertex.x, y: vertex.y, z: vertex.z }] }
}

/** Drop the last vertex; undoing from a closed polygon opens it again. */
export function undoVertex(draft: PolygonDraft): PolygonDraft {
  if (draft.closed) return { ...draft, closed: false }
  return { ...draft, vertices: draft.vertices.slice(0, -1) }
}

export function canClose(draft: PolygonDraft): boolean {
  return !draft.closed && draft.vertices.length >= MIN_DRAFT_VERTICES
}

export function closeDraft(draft: PolygonDraft): PolygonDraft {
  return canClose(draft) ? { ...draft, closed: true } : draft
}

export function isNearPoint(
  a: { x: number; y: number },
  b: { x: number; y: number },
  radius = CLOSE_RADIUS_PX,
): boolean {
  return Math.hypot(a.x - b.x, a.y - b.y) <= radius
}

export function draftToOp(
  draft: PolygonDraft,
  mode: PolygonMode,
  zRange: { minZ: number; maxZ: number } | null,
): PolygonOp {
  return {
    type: 'polygon',
    mode,
    polygon: draft.vertices.map((vertex) => [vertex.x, vertex.y]),
    zRange: zRange ? { ...zRange } : null,
  }
}

/** Where the ray meets the horizontal plane at height `z`, or null when it points away or runs level. */
export function intersectHorizontalPlane(ray: RayLike, z: number): Vec3Like | null {
  if (ray.direction.z === 0) return null
  const t = (z - ray.origin.z) / ray.direction.z
  if (!(t > 0)) return null
  return {
    x: ray.origin.x + ray.direction.x * t,
    y: ray.origin.y + ray.direction.y * t,
    z,
  }
}
