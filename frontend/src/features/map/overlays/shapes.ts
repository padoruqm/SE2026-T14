/**
 * Geometry for map overlays: annotation shapes read leniently from the annotations API, and
 * extent rings (an export's site polygon). Used by the export map; meant for the explore map too.
 */
export type LonLat = [number, number]

/** Teal: no other map feature uses it (tiles grey, surveys amber, sites by status, pins pink). */
export const EXTENT_COLOR = '#3ee8d0'

/** An outline to draw with `ExtentLayer`, for example an export's site polygon. */
export interface Extent {
  id: string
  /** Closed or open WGS84 ring of `[lon, lat]`. */
  ring: LonLat[]
  /** Tooltip text, for example the export's file name. */
  label?: string
}
export type MapShapeKind = 'point' | 'line' | 'polygon'

/**
 * An annotation as the map overlays draw it. The annotations API may grow line and polygon kinds
 * (measurements); this reads whatever it returns and falls back to the point (`lon`, `lat`).
 */
export interface MapAnnotation {
  id: string
  title: string
  note: string
  kind: MapShapeKind
  /** One vertex for a point, the vertices of a line, the open ring of a polygon. */
  lonlat: LonLat[]
  createdBy: string
  createdAt: string
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)
const finite = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value)
const text = (value: unknown): string => (typeof value === 'string' ? value : '')

function vertices(value: unknown): LonLat[] {
  if (!Array.isArray(value)) return []
  return value.flatMap((entry) =>
    Array.isArray(entry) && finite(entry[0]) && finite(entry[1])
      ? [[entry[0], entry[1]] as LonLat]
      : [],
  )
}

/** Vertices from `lonlat` (`[[lon, lat], ...]`) or a GeoJSON-like `geometry`. */
function shapeOf(value: Record<string, unknown>): { kind: MapShapeKind; lonlat: LonLat[] } | null {
  const declared = text(value.kind).toLowerCase()
  let points = vertices(value.lonlat)
  let polygon = /polygon|area/.test(declared)
  if (!points.length && isRecord(value.geometry)) {
    const { type, coordinates } = value.geometry
    if (type === 'LineString') points = vertices(coordinates)
    if (type === 'Polygon' && Array.isArray(coordinates)) {
      points = vertices(coordinates[0])
      polygon = true
    }
  }
  // A closed ring repeats its first vertex; drop it.
  const [first] = points
  const last = points[points.length - 1]
  if (points.length > 3 && first && last && first[0] === last[0] && first[1] === last[1]) {
    points = points.slice(0, -1)
    polygon = polygon || !/line|distance|path/.test(declared)
  }
  if (polygon && points.length >= 3) return { kind: 'polygon', lonlat: points }
  if (points.length >= 2) return { kind: 'line', lonlat: points }
  if (finite(value.lon) && finite(value.lat)) {
    return { kind: 'point', lonlat: [[value.lon, value.lat]] }
  }
  return points.length === 1 ? { kind: 'point', lonlat: points } : null
}

export function parseMapAnnotations(body: unknown): MapAnnotation[] {
  if (!Array.isArray(body)) return []
  return body.flatMap((entry) => {
    if (!isRecord(entry) || !text(entry.id)) return []
    const shape = shapeOf(entry)
    if (!shape) return []
    return [
      {
        id: text(entry.id),
        title: text(entry.title) || 'Untitled',
        note: text(entry.note),
        ...shape,
        createdBy: text(entry.createdBy),
        createdAt: text(entry.createdAt),
      },
    ]
  })
}

/** Ray casting; points on an edge may fall either way. */
export function inRing(point: LonLat, ring: readonly LonLat[]): boolean {
  const [x, y] = point
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i]!
    const [xj, yj] = ring[j]!
    if (yi > y !== yj > y && x < xi + ((y - yi) * (xj - xi)) / (yj - yi)) inside = !inside
  }
  return inside
}

/** An annotation belongs to the extent when one of its vertices lies inside it. */
export function insideExtent(annotation: MapAnnotation, ring: readonly LonLat[]): boolean {
  return annotation.lonlat.some((vertex) => inRing(vertex, ring))
}

export interface ExtentSize {
  width: number
  height: number
  /** Shoelace area of the ring, in the square units of its CRS. */
  area: number
}

/** Width and height of the ring's bounding box and its area, in the ring's CRS units. */
export function extentSize(ring: readonly LonLat[] | null | undefined): ExtentSize | null {
  if (!ring || ring.length < 3) return null
  const xs = ring.map(([x]) => x)
  const ys = ring.map(([, y]) => y)
  let twice = 0
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    twice += ring[j]![0] * ring[i]![1] - ring[i]![0] * ring[j]![1]
  }
  return {
    width: Math.max(...xs) - Math.min(...xs),
    height: Math.max(...ys) - Math.min(...ys),
    area: Math.abs(twice) / 2,
  }
}
