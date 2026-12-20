import type { Vec3 } from '@/features/measure'

import type { Annotation, AnnotationCreate } from './api'
import type { DraftValues } from './form'

/** What the 3D editor knows about the site it shows (a subset of the editor's `Site`). */
export interface SceneSite {
  id: string
  /** The CRS of the dataset; the viewer's world coordinates are in it. */
  crs: string
  /** The site rectangle in `crs` (closed ring). */
  polygonCrs: [number, number][]
  /** The bounds of the built dataset, null before the first build. */
  bounds: {
    minX: number
    minY: number
    minZ: number
    maxX: number
    maxY: number
    maxZ: number
  } | null
}

/** An annotation placed in the 3D view. */
export interface ScenePlacement {
  annotation: Annotation
  /** World position of the marker. */
  point: Vec3
  /** False when the annotation has no z: the marker then sits at the middle height of the site. */
  heightKnown: boolean
  /** A measured line or polygon: its vertices in world coordinates (the pin is the first). */
  shape?: { points: Vec3[]; closed: boolean }
}

/** A point picked in the 3D view, waiting for its title. */
export interface PickedPoint extends Vec3 {
  crs: string
  siteId: string
}

export function sameCrs(a: string | null | undefined, b: string | null | undefined): boolean {
  return !!a && !!b && a.trim().toUpperCase() === b.trim().toUpperCase()
}

/** Even-odd test; points on an edge may fall either way, which does not matter for markers. */
export function pointInRing(
  x: number,
  y: number,
  ring: readonly (readonly [number, number])[],
): boolean {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i]!
    const [xj, yj] = ring[j]!
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}

function insideSite(site: SceneSite, x: number, y: number): boolean {
  if (site.polygonCrs.length >= 3) return pointInRing(x, y, site.polygonCrs)
  const b = site.bounds
  return !!b && x >= b.minX && x <= b.maxX && y >= b.minY && y <= b.maxY
}

/** Middle of the site's height range, where annotations without z are drawn. */
export function middleHeight(site: SceneSite): number | null {
  return site.bounds ? (site.bounds.minZ + site.bounds.maxZ) / 2 : null
}

/**
 * The annotations of the project that belong in this site's 3D view: same CRS (x and y are then
 * world coordinates, no conversion) and inside the site rectangle (a line or polygon when any
 * vertex is). The others are counted, so the panel can say they exist.
 */
export function placeAnnotations(
  annotations: readonly Annotation[],
  site: SceneSite,
): { placed: ScenePlacement[]; outside: number } {
  const placed: ScenePlacement[] = []
  const middle = middleHeight(site)
  for (const annotation of annotations) {
    const { x, y, z } = annotation
    if (!sameCrs(annotation.crs, site.crs) || !Number.isFinite(x) || !Number.isFinite(y)) continue
    if (annotation.kind !== 'point' && annotation.points?.length) {
      const vertices = annotation.points
      if (!vertices.some(([vx, vy]) => insideSite(site, vx as number, vy as number))) continue
      if (middle === null && vertices.some(([, , vz]) => vz === null)) continue
      const points = vertices.map(([vx, vy, vz]) => ({
        x: vx as number,
        y: vy as number,
        z: vz ?? middle!,
      }))
      placed.push({
        annotation,
        point: points[0]!,
        heightKnown: vertices.every(([, , vz]) => vz !== null),
        shape: { points, closed: annotation.kind === 'polygon' },
      })
      continue
    }
    if (!insideSite(site, x, y)) continue
    const height = z ?? middle
    if (height === null) continue
    placed.push({ annotation, point: { x, y, z: height }, heightKnown: z !== null })
  }
  return { placed, outside: annotations.length - placed.length }
}

/** Millimetres are finer than any LiDAR point; the picked float coordinates are rounded to them. */
const round3 = (value: number) => Math.round(value * 1000) / 1000

/** The POST body for an annotation picked in 3D: x, y, z in the site's CRS; the server adds lon/lat. */
export function pickedAnnotationInput(point: PickedPoint, values: DraftValues): AnnotationCreate {
  return {
    title: values.title,
    x: round3(point.x),
    y: round3(point.y),
    z: round3(point.z),
    crs: point.crs,
    siteId: point.siteId,
    ...(values.note === null ? {} : { note: values.note }),
    ...(values.attributes === null ? {} : { attributes: values.attributes }),
  }
}

/** How far from an annotation "Go to" puts the camera: about a tenth of the site, 30 to 250 m. */
export function goToDistance(site: SceneSite): number {
  const b = site.bounds
  if (!b) return 80
  const diagonal = Math.hypot(b.maxX - b.minX, b.maxY - b.minY)
  return Math.min(250, Math.max(30, diagonal * 0.12))
}

/** `E 304012.35  N 6161203.10  z 12.40 m` for a projected CRS (metres). */
export function formatScenePoint(point: Vec3): string {
  return `E ${point.x.toFixed(2)}  N ${point.y.toFixed(2)}  z ${point.z.toFixed(2)} m`
}
