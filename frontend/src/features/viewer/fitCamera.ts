import type { Vec3 } from '@/features/measure'

export interface Bounds3 {
  min: Vec3
  max: Vec3
}

/** Potree's view angles: `yaw` turns about +Z, `pitch` tilts the view up (+) or down (-). */
export interface ViewAngles {
  yaw: number
  pitch: number
}

/** A top-oblique view from the south-south-west, so north stays roughly up as on the map. */
export const DEFAULT_VIEW_ANGLES: ViewAngles = { yaw: -Math.PI / 9, pitch: -0.9 }

/** The angles of the camera presets, as Potree's own setTopView/FrontView/LeftView use them. */
export const PRESET_ANGLES = {
  top: { yaw: 0, pitch: -Math.PI / 2 },
  front: { yaw: 0, pitch: 0 },
  side: { yaw: -Math.PI / 2, pitch: 0 },
} as const satisfies Record<string, ViewAngles>

export interface FitOptions {
  /** Vertical field of view in degrees (three.js and Potree use the vertical one). */
  fov: number
  /** Canvas width divided by height. */
  aspect: number
  /** Room left around the cloud, as a fraction of the half-size of the view. */
  margin?: number
}

type V = [number, number, number]

const dot = (a: V, b: V) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
const cross = (a: V, b: V): V => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
]

/** The camera axes Potree derives from yaw and pitch: right, up and forward. */
export function viewBasis({ yaw, pitch }: ViewAngles): { right: V; up: V; forward: V } {
  // Potree: (0, 1, 0) turned by pitch about X, then by yaw about Z.
  const forward: V = [
    -Math.sin(yaw) * Math.cos(pitch),
    Math.cos(yaw) * Math.cos(pitch),
    Math.sin(pitch),
  ]
  const right: V = [Math.cos(yaw), Math.sin(yaw), 0]
  return { right, up: cross(right, forward), forward }
}

function corners({ min, max }: Bounds3): V[] {
  const result: V[] = []
  for (const x of [min.x, max.x])
    for (const y of [min.y, max.y]) for (const z of [min.z, max.z]) result.push([x, y, z])
  return result
}

/**
 * Where to put the camera so the whole box fills the view as tightly as it can from these
 * angles: every corner inside the frustum, the projected box centred. Works in doubles around
 * the box centre, so UTM-sized coordinates keep their precision.
 */
export function fitCamera(
  bounds: Bounds3,
  angles: ViewAngles,
  { fov, aspect, margin = 0.06 }: FitOptions,
): { position: Vec3; target: Vec3 } {
  const { right, up, forward } = viewBasis(angles)
  const tanV = Math.tan((fov * Math.PI) / 360) * (1 - margin)
  const tanH = tanV * (aspect > 0 ? aspect : 1)
  const centre: V = [
    (bounds.min.x + bounds.max.x) / 2,
    (bounds.min.y + bounds.max.y) / 2,
    (bounds.min.z + bounds.max.z) / 2,
  ]
  // Corners in camera axes, relative to the centre: x right, y up, z away from the camera.
  const local = corners(bounds).map((corner) => {
    const d: V = [corner[0] - centre[0], corner[1] - centre[1], corner[2] - centre[2]]
    return [dot(d, right), dot(d, up), dot(d, forward)] as V
  })
  const size = Math.max(...local.map(([x, y, z]) => Math.hypot(x, y, z)), 1e-6)

  // Camera at offset (sx, sy) across the view and distance D back from the centre.
  let sx = 0
  let sy = 0
  let distance = size
  for (let round = 0; round < 8; round++) {
    distance = Math.max(
      ...local.map(([x, y, z]) =>
        Math.max(Math.abs(x - sx) / tanH - z, Math.abs(y - sy) / tanV - z),
      ),
      size * 0.05,
    )
    // Centre the projected box: shift sideways by the middle of its extents.
    const nx = local.map(([x, , z]) => (x - sx) / ((distance + z) * tanH))
    const ny = local.map(([, y, z]) => (y - sy) / ((distance + z) * tanV))
    const midX = (Math.max(...nx) + Math.min(...nx)) / 2
    const midY = (Math.max(...ny) + Math.min(...ny)) / 2
    if (Math.abs(midX) < 1e-4 && Math.abs(midY) < 1e-4) break
    sx += midX * distance * tanH
    sy += midY * distance * tanV
  }

  const centred: V = [
    centre[0] + right[0] * sx + up[0] * sy,
    centre[1] + right[1] * sx + up[1] * sy,
    centre[2] + right[2] * sx + up[2] * sy,
  ]
  const position: V = [
    centred[0] - forward[0] * distance,
    centred[1] - forward[1] * distance,
    centred[2] - forward[2] * distance,
  ]
  // The orbit pivot: where the line of sight crosses the level of the box centre (or, looking
  // almost level, its point nearest the centre), so the camera turns about the middle of the
  // site and not about a point under the ground.
  const along =
    Math.abs(forward[2]) > 0.1
      ? (centre[2] - position[2]) / forward[2]
      : dot([centre[0] - position[0], centre[1] - position[1], centre[2] - position[2]], forward)
  return {
    position: { x: position[0], y: position[1], z: position[2] },
    target: {
      x: position[0] + forward[0] * along,
      y: position[1] + forward[1] * along,
      z: position[2] + forward[2] * along,
    },
  }
}

/**
 * A close view of one point, keeping the direction the camera looks from but never flatter than
 * about 25 degrees down nor straight down, so the ground around the point stays readable.
 */
export function closeUpCamera(
  point: Vec3,
  angles: ViewAngles,
  distance: number,
): { position: Vec3; target: Vec3 } {
  const pitch = Math.min(-0.45, Math.max(-1.35, angles.pitch))
  const { forward } = viewBasis({ yaw: angles.yaw, pitch })
  return {
    position: {
      x: point.x - forward[0] * distance,
      y: point.y - forward[1] * distance,
      z: point.z - forward[2] * distance,
    },
    target: { ...point },
  }
}
