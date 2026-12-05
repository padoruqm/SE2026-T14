import { describe, expect, it, vi } from 'vitest'

import {
  PICK_WINDOW_PX,
  createPickingService,
  pickPoint,
  pickedAttributes,
  pickingServiceFor,
  disposePickingService,
  type PickEvent,
} from '../pickingService'
import { fakePicking } from './fakePicking'

function handlers() {
  return { onClick: vi.fn<(event: PickEvent) => void>(), onRelease: vi.fn<() => void>() }
}

describe('picking service', () => {
  it('gives clicks to exactly one owner and tells the displaced one', () => {
    const fake = fakePicking()
    const measure = handlers()
    const polygon = handlers()

    fake.picking.claim('measure', measure)
    fake.click()
    expect(measure.onClick).toHaveBeenCalledTimes(1)

    fake.picking.claim('polygon', polygon)
    expect(measure.onRelease).toHaveBeenCalledTimes(1)
    expect(fake.picking.owner).toBe('polygon')
    fake.click()
    expect(measure.onClick).toHaveBeenCalledTimes(1)
    expect(polygon.onClick).toHaveBeenCalledTimes(1)
  })

  it('does not tell an owner that releases itself, and a stale release does nothing', () => {
    const fake = fakePicking()
    const first = handlers()
    const second = handlers()
    const releaseFirst = fake.picking.claim('measure', first)
    const releaseSecond = fake.picking.claim('annotate', second)

    releaseFirst()
    expect(fake.picking.owner).toBe('annotate')
    releaseSecond()
    expect(fake.picking.owner).toBeNull()
    expect(second.onRelease).not.toHaveBeenCalled()
    fake.click()
    expect(second.onClick).not.toHaveBeenCalled()
  })

  it('restores the cursor from before any tool, whatever the order of claims', () => {
    const fake = fakePicking()
    fake.canvas.style.cursor = 'grab'
    const releaseA = fake.picking.claim('measure', handlers())
    expect(fake.canvas.style.cursor).toBe('crosshair')
    fake.picking.claim('polygon', handlers())
    releaseA()
    expect(fake.canvas.style.cursor).toBe('crosshair')
    fake.picking.releaseAll()
    expect(fake.canvas.style.cursor).toBe('grab')
  })

  it('ignores drags and other buttons', () => {
    const fake = fakePicking()
    const tool = handlers()
    fake.picking.claim('measure', tool)
    const press = (type: string, x: number, button = 0) =>
      fake.canvas.dispatchEvent(new MouseEvent(type, { clientX: x, clientY: 10, button }))
    press('pointerdown', 10)
    press('pointerup', 30)
    press('pointerdown', 10, 2)
    press('pointerup', 10, 2)
    expect(tool.onClick).not.toHaveBeenCalled()
    press('pointerdown', 10)
    press('pointerup', 13)
    expect(tool.onClick).toHaveBeenCalledTimes(1)
    expect(tool.onClick.mock.calls[0]![0].mouse).toEqual({ x: 13, y: 10 })
  })

  it('reports a quick second click at the same spot as a double click', () => {
    const fake = fakePicking()
    const tool = { ...handlers(), onDoubleClick: vi.fn<(event: PickEvent) => void>() }
    fake.picking.claim('measure', tool)
    fake.click(10, 10, 5000)
    fake.click(12, 11, 5200)
    expect(tool.onClick).toHaveBeenCalledTimes(1)
    expect(tool.onDoubleClick).toHaveBeenCalledTimes(1)
    // Too slow, or too far: two clicks.
    fake.click(10, 10, 9000)
    fake.click(10, 10, 9500)
    fake.click(40, 10, 9600)
    expect(tool.onClick).toHaveBeenCalledTimes(4)
  })

  it("stops Potree's double-click zoom while a tool owns the clicks", () => {
    const fake = fakePicking()
    document.body.append(fake.canvas)
    const potreeZoom = vi.fn<() => void>()
    fake.canvas.addEventListener('dblclick', potreeZoom)
    const fire = () => fake.canvas.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }))

    fire()
    expect(potreeZoom).toHaveBeenCalledTimes(1)
    const release = fake.picking.claim('measure', handlers())
    fire()
    expect(potreeZoom).toHaveBeenCalledTimes(1)
    release()
    fire()
    expect(potreeZoom).toHaveBeenCalledTimes(2)
    fake.canvas.remove()
  })

  it('picks lazily, once per click, with the attributes of the point', () => {
    const fake = fakePicking()
    fake.next.hit = { x: 1, y: 2, z: 3, classification: 2, intensity: 40 }
    const seen: unknown[] = []
    fake.picking.claim('measure', {
      onClick: (event) => {
        seen.push(event.pick(), event.pick())
      },
    })
    fake.click()
    expect(seen).toEqual([
      { x: 1, y: 2, z: 3, attributes: { classification: 2, intensity: 40 } },
      { x: 1, y: 2, z: 3, attributes: { classification: 2, intensity: 40 } },
    ])
  })

  it('releases and forgets everything on dispose', () => {
    const fake = fakePicking()
    const tool = handlers()
    const listener = vi.fn<(owner: string | null) => void>()
    fake.picking.onOwnerChange(listener)
    fake.picking.claim('measure', tool)
    expect(listener).toHaveBeenLastCalledWith('measure')
    fake.picking.dispose()
    expect(tool.onRelease).toHaveBeenCalledTimes(1)
    expect(listener).toHaveBeenLastCalledWith(null)
    fake.click()
    expect(tool.onClick).not.toHaveBeenCalled()
  })

  it('keeps one service per viewer', () => {
    const viewer = {
      renderer: { domElement: document.createElement('canvas') },
      scene: { pointclouds: [], getActiveCamera: () => ({}) as never },
    }
    const potree = { Utils: { getMousePointCloudIntersection: () => null } }
    const service = pickingServiceFor(viewer, potree)
    expect(pickingServiceFor(viewer, potree)).toBe(service)
    const tool = handlers()
    service.claim('measure', tool)
    disposePickingService(viewer)
    expect(tool.onRelease).toHaveBeenCalled()
    expect(pickingServiceFor(viewer, potree)).not.toBe(service)
  })
})

describe('pickPoint', () => {
  function viewerWith(clouds: unknown[]) {
    const canvas = document.createElement('canvas')
    Object.defineProperty(canvas, 'clientWidth', { value: 800 })
    Object.defineProperty(canvas, 'clientHeight', { value: 600 })
    return {
      renderer: { domElement: canvas },
      scene: {
        pointclouds: clouds,
        getActiveCamera: () => ({ position: { x: 0, y: 0, z: 100 } }) as never,
      },
    }
  }

  it('uses a small window and the point nearest the camera', () => {
    const near = { position: { x: 0, y: 0, z: 50 }, classification: new Uint8Array([6]) }
    const far = { position: { x: 0, y: 0, z: 0 }, classification: new Uint8Array([2]) }
    const a = { pick: vi.fn<() => typeof far>(() => far) }
    const b = { pick: vi.fn<() => typeof near>(() => near) }
    const potree = {
      Utils: {
        mouseToRay: vi.fn<() => string>(() => 'ray'),
        getMousePointCloudIntersection: vi.fn<() => null>(),
      },
    }

    const hit = pickPoint(viewerWith([a, b]), potree, { x: 100, y: 200 })

    expect(hit).toEqual({ x: 0, y: 0, z: 50, attributes: { classification: 6 } })
    expect(a.pick).toHaveBeenCalledWith(expect.anything(), expect.anything(), 'ray', {
      x: 100,
      y: 400,
      pickWindowSize: PICK_WINDOW_PX,
    })
    expect(potree.Utils.getMousePointCloudIntersection).not.toHaveBeenCalled()
    expect(PICK_WINDOW_PX).toBeLessThan(20)
  })

  it('returns null where no point is under the cursor', () => {
    const potree = {
      Utils: { mouseToRay: () => 'ray', getMousePointCloudIntersection: vi.fn<() => null>() },
    }
    expect(pickPoint(viewerWith([{ pick: () => null }]), potree, { x: 1, y: 1 })).toBeNull()
  })

  it('reads the LAS attributes Potree decodes', () => {
    expect(
      pickedAttributes({
        position: { x: 0, y: 0, z: 0 },
        classification: [9],
        intensity: new Uint16Array([812]),
        'return number': [1],
        'number of returns': [2],
        rgba: [0, 0, 0, 255],
      }),
    ).toEqual({ classification: 9, intensity: 812, returnNumber: 1, numberOfReturns: 2 })
    expect(pickedAttributes(undefined)).toEqual({})
  })

  it('creates services that need no Potree beyond the click helper in tests', () => {
    const service = createPickingService(viewerWith([]), {
      Utils: { getMousePointCloudIntersection: () => null },
    })
    expect(service.pickAt({ x: 1, y: 1 })).toBeNull()
  })
})
