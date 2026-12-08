import { describe, expect, it } from 'vitest'

import {
  DEFAULT_VIEW_ANGLES,
  PRESET_ANGLES,
  closeUpCamera,
  fitCamera,
  viewBasis,
  type Bounds3,
} from '../fitCamera'
import { projectToScreen } from '../projection'

// The Kiama Harbour site: 724 x 602 m, 53 m of relief, in EPSG:28356.
const SITE: Bounds3 = {
  min: { x: 303637.78, y: 6160903.17, z: -3.15 },
  max: { x: 304361.76, y: 6161504.89, z: 49.99 },
}

/** A three.js-style camera (column-major matrices) at `position` looking at `target`. */
function camera(
  position: { x: number; y: number; z: number },
  target: typeof position,
  fov: number,
  aspect: number,
) {
  const f = [target.x - position.x, target.y - position.y, target.z - position.z]
  const fl = Math.hypot(f[0]!, f[1]!, f[2]!)
  const fw = f.map((v) => v / fl)
  let r = [fw[1]! * 1 - 0, 0 - fw[0]! * 1, 0]
  if (Math.hypot(r[0]!, r[1]!) < 1e-9) r = [1, 0, 0]
  const rl = Math.hypot(r[0]!, r[1]!, r[2]!)
  r = r.map((v) => v / rl)
  const u = [
    r[1]! * fw[2]! - r[2]! * fw[1]!,
    r[2]! * fw[0]! - r[0]! * fw[2]!,
    r[0]! * fw[1]! - r[1]! * fw[0]!,
  ]
  const p = [position.x, position.y, position.z]
  const d = (a: number[]) => a[0]! * p[0]! + a[1]! * p[1]! + a[2]! * p[2]!
  // View matrix rows: right, up, -forward.
  const view = [
    r[0],
    u[0],
    -fw[0]!,
    0,
    r[1],
    u[1],
    -fw[1]!,
    0,
    r[2],
    u[2],
    -fw[2]!,
    0,
    -d(r),
    -d(u),
    d(fw),
    1,
  ] as number[]
  const t = 1 / Math.tan((fov * Math.PI) / 360)
  const near = 0.1
  const far = 1e6
  const projection = [
    t / aspect,
    0,
    0,
    0,
    0,
    t,
    0,
    0,
    0,
    0,
    -(far + near) / (far - near),
    -1,
    0,
    0,
    (-2 * far * near) / (far - near),
    0,
  ]
  return { matrixWorldInverse: { elements: view }, projectionMatrix: { elements: projection } }
}

function screenExtent(bounds: Bounds3, angles: { yaw: number; pitch: number }, aspect: number) {
  const width = 1000 * aspect
  const height = 1000
  const { position, target } = fitCamera(bounds, angles, { fov: 60, aspect })
  const cam = camera(position, target, 60, aspect)
  const points = []
  for (const x of [bounds.min.x, bounds.max.x])
    for (const y of [bounds.min.y, bounds.max.y])
      for (const z of [bounds.min.z, bounds.max.z])
        points.push(projectToScreen({ x, y, z }, cam, width, height))
  const xs = points.map((p) => p.x / width)
  const ys = points.map((p) => p.y / height)
  return {
    visible: points.every((p) => p.visible),
    left: Math.min(...xs),
    right: Math.max(...xs),
    top: Math.min(...ys),
    bottom: Math.max(...ys),
  }
}

describe('viewBasis', () => {
  it('follows Potree: yaw 0 looks north, pitch -90 degrees looks down with north up', () => {
    const level = viewBasis({ yaw: 0, pitch: 0 })
    expect(level.forward[1]).toBeCloseTo(1)
    const top = viewBasis(PRESET_ANGLES.top)
    expect(top.forward[2]).toBeCloseTo(-1)
    expect(top.up[1]).toBeCloseTo(1)
    expect(top.right[0]).toBeCloseTo(1)
  })
})

describe('fitCamera', () => {
  it.each([
    ['default 3/4 view, wide stage', DEFAULT_VIEW_ANGLES, 1366 / 637],
    ['default 3/4 view, tall stage', DEFAULT_VIEW_ANGLES, 560 / 760],
    ['top view', PRESET_ANGLES.top, 16 / 9],
    ['front view', PRESET_ANGLES.front, 16 / 9],
    ['side view', PRESET_ANGLES.side, 4 / 3],
  ])('keeps the whole site in view and fills it tightly (%s)', (_name, angles, aspect) => {
    const extent = screenExtent(SITE, angles, aspect)
    expect(extent.visible).toBe(true)
    // Centred, with the margin on the tighter axis only.
    expect(extent.left + extent.right).toBeCloseTo(1, 2)
    expect(extent.top + extent.bottom).toBeCloseTo(1, 2)
    const fill = Math.max(extent.right - extent.left, extent.bottom - extent.top)
    expect(fill).toBeGreaterThan(0.9)
    expect(fill).toBeLessThanOrEqual(1)
  })

  it('looks down on the site from the south-south-west by default', () => {
    const { position, target } = fitCamera(SITE, DEFAULT_VIEW_ANGLES, { fov: 60, aspect: 2 })
    expect(position.z).toBeGreaterThan(SITE.max.z)
    expect(position.y).toBeLessThan(target.y)
    expect(position.x).toBeLessThan(target.x)
  })
})

describe('closeUpCamera', () => {
  it('stays at the distance asked for and never looks flatter than about 25 degrees', () => {
    const point = { x: 304000, y: 6161200, z: 12 }
    const { position, target } = closeUpCamera(point, { yaw: 0, pitch: 0 }, 80)
    expect(target).toEqual(point)
    expect(
      Math.hypot(position.x - point.x, position.y - point.y, position.z - point.z),
    ).toBeCloseTo(80)
    expect(position.z - point.z).toBeGreaterThan(80 * Math.sin(0.4))
  })
})
