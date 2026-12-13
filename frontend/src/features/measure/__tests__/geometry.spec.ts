import { describe, expect, it } from 'vitest'

import {
  labelAnchor,
  measurePolygon,
  measurePolyline,
  measureSegment,
  ringSelfIntersects,
  signedArea,
} from '../geometry'
import { formatArea, formatDistance, formatSignedDistance, formatSlope, signed } from '../units'

// The right triangle of the backend tests (EPSG:28356): legs 30 m east and 40 m north, the
// second leg rising 30 m, so its slope length is 50 m.
const A = { x: 303000, y: 6161000, z: 2 }
const B = { x: 303030, y: 6161000, z: 2 }
const C = { x: 303030, y: 6161040, z: 32 }

describe('measure geometry', () => {
  it('measures a polyline exactly', () => {
    const line = measurePolyline([A, B, C])

    expect(line.length2d).toBe(70)
    expect(line.length3d).toBe(80)
    expect(line.heightDiff).toBe(30)
    expect(line.segments.map((s) => [s.length2d, s.length3d, s.dz, s.slopePercent])).toEqual([
      [30, 30, 0, 0],
      [40, 50, 30, 75],
    ])
    expect(line.segments[1]!.slopeDeg).toBeCloseTo((Math.atan2(3, 4) * 180) / Math.PI, 12)
  })

  it('measures a polygon: horizontal area and perimeter of the closed ring', () => {
    const ring = measurePolygon([A, B, C])

    expect(ring.area).toBe(600)
    expect(ring.perimeter).toBe(120)
    expect(ring.perimeter3d).toBeCloseTo(30 + 50 + Math.hypot(30, 40, 30), 9)
    expect(ring.segments).toHaveLength(3)
    expect(ring.selfIntersecting).toBe(false)
    expect(measurePolygon([A, C, B]).area).toBe(600)
  })

  it('keeps precision with survey coordinates', () => {
    const square = [
      { x: 6161000.25, y: 6161000.25, z: 0 },
      { x: 6161000.75, y: 6161000.25, z: 0 },
      { x: 6161000.75, y: 6161000.75, z: 0 },
      { x: 6161000.25, y: 6161000.75, z: 0 },
    ]
    expect(signedArea(square)).toBe(0.25)
    expect(signedArea([...square].reverse())).toBe(-0.25)
  })

  it('flags a ring whose edges cross', () => {
    const bowTie = [A, C, B, { x: 303000, y: 6161040, z: 0 }]
    expect(ringSelfIntersects(bowTie)).toBe(true)
    expect(measurePolygon(bowTie).selfIntersecting).toBe(true)
    expect(ringSelfIntersects([A, B, C, { x: 303000, y: 6161040, z: 0 }])).toBe(false)
  })

  it('puts the area label at the centroid', () => {
    const anchor = labelAnchor([
      { x: 0, y: 0, z: 1 },
      { x: 4, y: 0, z: 1 },
      { x: 4, y: 2, z: 3 },
      { x: 0, y: 2, z: 3 },
    ])
    expect(anchor).toEqual({ x: 2, y: 1, z: 2 })
  })

  it('has no slope percent for a vertical leg', () => {
    const segment = measureSegment(A, { ...A, z: 10 })
    expect(segment.slopePercent).toBeNull()
    expect(segment.slopeDeg).toBe(90)
  })
})

describe('measure formats', () => {
  it('shows centimetres with the unit of the CRS', () => {
    expect(formatDistance(1234.5678, 'EPSG:28356')).toBe('1,234.57 m')
    expect(formatDistance(2, 'EPSG:999999')).toBe('2.00 units')
    expect(formatSignedDistance(-0.784, 'EPSG:28356')).toBe('−0.78 m')
    expect(formatSignedDistance(0.001, 'EPSG:28356')).toBe('0.00 m')
    expect(formatArea(600, 'EPSG:28356')).toBe('600.0 m²')
    expect(formatArea(13699.21, 'EPSG:7856')).toBe('13,699.2 m² (1.37 ha)')
  })

  it('writes signs with a minus and never -0.0', () => {
    expect(signed(-0.04, 1)).toBe('0.0')
    expect(signed(-0.5, 1)).toBe('−0.5')
    expect(formatSlope(36.8699, 75)).toBe('+36.9° (+75.0 %)')
    expect(formatSlope(-90, null)).toBe('−90.0°')
  })
})
