import { describe, expect, it, vi } from 'vitest'

import { pickWorldPoint } from '../picking'
import {
  addVertex,
  canClose,
  closeDraft,
  draftToOp,
  emptyDraft,
  intersectHorizontalPlane,
  isNearPoint,
  undoVertex,
} from '../polygonDraft'
import { validateOp } from '../recipe'
import { fakePotree, fakeViewer } from './fakes'

const v = (x: number, y: number, z = 5) => ({ x, y, z })

describe('polygon draft', () => {
  it('collects vertices, undoes them and closes from three', () => {
    let draft = emptyDraft()
    expect(canClose(draft)).toBe(false)
    draft = addVertex(draft, v(0, 0))
    draft = addVertex(draft, v(10, 0))
    expect(closeDraft(draft).closed).toBe(false)
    draft = addVertex(draft, v(10, 10))
    expect(canClose(draft)).toBe(true)

    const closed = closeDraft(draft)
    expect(closed.closed).toBe(true)
    expect(addVertex(closed, v(1, 1)).vertices).toHaveLength(3)

    expect(undoVertex(closed).closed).toBe(false)
    expect(undoVertex(closed).vertices).toHaveLength(3)
    expect(undoVertex(draft).vertices).toHaveLength(2)
    expect(undoVertex(emptyDraft()).vertices).toEqual([])
  })

  it('does not change the draft it was given', () => {
    const draft = addVertex(emptyDraft(), v(1, 2))
    addVertex(draft, v(3, 4))
    expect(draft.vertices).toHaveLength(1)
  })

  it('becomes a polygon op with x and y only', () => {
    const draft = closeDraft(
      [v(0, 0, 100), v(10, 0, 101), v(10, 10, 102)].reduce(addVertex, emptyDraft()),
    )
    const op = draftToOp(draft, 'outside', { minZ: 1, maxZ: 5 })
    expect(op).toEqual({
      type: 'polygon',
      mode: 'outside',
      polygon: [
        [0, 0],
        [10, 0],
        [10, 10],
      ],
      zRange: { minZ: 1, maxZ: 5 },
    })
    expect(validateOp(op)).toEqual([])
    expect(draftToOp(draft, 'inside', null).zRange).toBeNull()
  })

  it('knows when a click is on the first vertex', () => {
    expect(isNearPoint({ x: 100, y: 100 }, { x: 105, y: 95 })).toBe(true)
    expect(isNearPoint({ x: 100, y: 100 }, { x: 130, y: 100 })).toBe(false)
  })

  it('finds where a ray meets a horizontal plane', () => {
    const point = intersectHorizontalPlane(
      { origin: { x: 0, y: 0, z: 100 }, direction: { x: 1, y: 2, z: -1 } },
      40,
    )
    expect(point).toEqual({ x: 60, y: 120, z: 40 })
    expect(
      intersectHorizontalPlane(
        { origin: { x: 0, y: 0, z: 10 }, direction: { x: 1, y: 0, z: 1 } },
        5,
      ),
    ).toBeNull()
    expect(
      intersectHorizontalPlane(
        { origin: { x: 0, y: 0, z: 10 }, direction: { x: 1, y: 0, z: 0 } },
        5,
      ),
    ).toBeNull()
  })
})

describe('picking', () => {
  it('uses the point under the cursor, else the plane at the fallback height', () => {
    const viewer = fakeViewer()
    const potree = fakePotree()
    vi.mocked(potree.Utils.getMousePointCloudIntersection).mockReturnValueOnce({
      location: { x: 1, y: 2, z: 3 },
    })
    expect(pickWorldPoint(viewer, potree, { x: 5, y: 5 }, 50)).toEqual({ x: 1, y: 2, z: 3 })
    expect(pickWorldPoint(viewer, potree, { x: 5, y: 5 }, 50)).toEqual({ x: 0, y: 0, z: 50 })
    expect(pickWorldPoint(viewer, potree, { x: 5, y: 5 }, null)).toBeNull()
  })
})
