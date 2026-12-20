import type { Vec3 } from './measurement'

/** One leg of a polyline or ring, in the units of the CRS. */
export interface SegmentMeasure {
  from: Vec3
  to: Vec3
  /** Length in the XY plane. */
  length2d: number
  /** Straight-line length. */
  length3d: number
  /** `to.z - from.z`. */
  dz: number
  /** Angle above the horizontal, -90 to 90 degrees. */
  slopeDeg: number
  /** `dz / length2d` in percent; null for a vertical leg. */
  slopePercent: number | null
}

export interface PolylineMeasure {
  segments: SegmentMeasure[]
  length2d: number
  length3d: number
  /** Last z minus first z. */
  heightDiff: number
}

export interface PolygonMeasure {
  segments: SegmentMeasure[]
  /** Horizontal area of the closed ring. */
  area: number
  /** Horizontal perimeter of the closed ring. */
  perimeter: number
  perimeter3d: number
  /** True when two edges cross: the area is then meaningless and the server refuses it. */
  selfIntersecting: boolean
}

export function measureSegment(from: Vec3, to: Vec3): SegmentMeasure {
  const length2d = Math.hypot(to.x - from.x, to.y - from.y)
  const dz = to.z - from.z
  return {
    from,
    to,
    length2d,
    length3d: Math.hypot(length2d, dz),
    dz,
    slopeDeg: (Math.atan2(dz, length2d) * 180) / Math.PI,
    slopePercent: length2d === 0 ? null : (100 * dz) / length2d,
  }
}

function pairs(points: readonly Vec3[], closed: boolean): [Vec3, Vec3][] {
  const result: [Vec3, Vec3][] = []
  for (let i = 0; i + 1 < points.length; i++) result.push([points[i]!, points[i + 1]!])
  if (closed && points.length > 2) result.push([points[points.length - 1]!, points[0]!])
  return result
}

const sum = (values: number[]) => values.reduce((total, value) => total + value, 0)

export function measurePolyline(points: readonly Vec3[]): PolylineMeasure {
  const segments = pairs(points, false).map(([a, b]) => measureSegment(a, b))
  return {
    segments,
    length2d: sum(segments.map((s) => s.length2d)),
    length3d: sum(segments.map((s) => s.length3d)),
    heightDiff: points.length > 1 ? points[points.length - 1]!.z - points[0]!.z : 0,
  }
}

/** Shoelace area relative to the first vertex (survey coordinates are large); CCW positive. */
export function signedArea(points: readonly { x: number; y: number }[]): number {
  if (points.length < 3) return 0
  const { x: ox, y: oy } = points[0]!
  let total = 0
  for (let i = 0; i < points.length; i++) {
    const a = points[i]!
    const b = points[(i + 1) % points.length]!
    total += (a.x - ox) * (b.y - oy) - (b.x - ox) * (a.y - oy)
  }
  return total / 2
}

function orientation(a: Vec3, b: Vec3, c: Vec3): number {
  const cross = (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x)
  return Math.sign(cross)
}

function segmentsCross(a: Vec3, b: Vec3, c: Vec3, d: Vec3): boolean {
  const o1 = orientation(a, b, c)
  const o2 = orientation(a, b, d)
  const o3 = orientation(c, d, a)
  const o4 = orientation(c, d, b)
  if (o1 !== o2 && o3 !== o4 && o1 !== 0 && o2 !== 0 && o3 !== 0 && o4 !== 0) return true
  const within = (p: Vec3, q: Vec3, r: Vec3) =>
    Math.min(p.x, q.x) <= r.x &&
    r.x <= Math.max(p.x, q.x) &&
    Math.min(p.y, q.y) <= r.y &&
    r.y <= Math.max(p.y, q.y)
  return (
    (o1 === 0 && within(a, b, c)) ||
    (o2 === 0 && within(a, b, d)) ||
    (o3 === 0 && within(c, d, a)) ||
    (o4 === 0 && within(c, d, b))
  )
}

/** Whether two non-adjacent edges of the closed ring touch or cross (as the server checks). */
export function ringSelfIntersects(points: readonly Vec3[]): boolean {
  const edges = pairs(points, true)
  for (let i = 0; i < edges.length; i++) {
    for (let j = i + 1; j < edges.length; j++) {
      const adjacent = j === i + 1 || (i === 0 && j === edges.length - 1)
      if (adjacent) continue
      if (segmentsCross(edges[i]![0], edges[i]![1], edges[j]![0], edges[j]![1])) return true
    }
  }
  return false
}

export function measurePolygon(points: readonly Vec3[]): PolygonMeasure {
  const segments = pairs(points, true).map(([a, b]) => measureSegment(a, b))
  return {
    segments,
    area: Math.abs(signedArea(points)),
    perimeter: sum(segments.map((s) => s.length2d)),
    perimeter3d: sum(segments.map((s) => s.length3d)),
    selfIntersecting: points.length > 3 && ringSelfIntersects(points),
  }
}

/** Where to put the label of a ring: its area centroid, or the mean of the vertices. */
export function labelAnchor(points: readonly Vec3[]): Vec3 {
  const mean = {
    x: sum(points.map((p) => p.x)) / points.length,
    y: sum(points.map((p) => p.y)) / points.length,
    z: sum(points.map((p) => p.z)) / points.length,
  }
  const area = signedArea(points)
  if (points.length < 3 || Math.abs(area) < 1e-9) return mean
  const { x: ox, y: oy } = points[0]!
  let cx = 0
  let cy = 0
  for (let i = 0; i < points.length; i++) {
    const a = points[i]!
    const b = points[(i + 1) % points.length]!
    const ax = a.x - ox
    const ay = a.y - oy
    const bx = b.x - ox
    const by = b.y - oy
    const cross = ax * by - bx * ay
    cx += (ax + bx) * cross
    cy += (ay + by) * cross
  }
  return { x: ox + cx / (6 * area), y: oy + cy / (6 * area), z: mean.z }
}
