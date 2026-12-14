import { describe, expect, it } from 'vitest'

import { useMeasureTool } from '../useMeasureTool'

const p = (x: number, y = 0, z = 0) => ({ x, y, z })

describe('measure tool state', () => {
  it('ignores picks until started, and forgets everything when stopped', () => {
    const tool = useMeasureTool()
    expect(tool.add(p(1))).toBe(false)
    tool.start()
    tool.add(p(1))
    expect(tool.vertices.value).toHaveLength(1)
    tool.stop()
    expect(tool.active.value).toBe(false)
    expect(tool.vertices.value).toEqual([])
  })

  it('point mode replaces the point and keeps its attributes', () => {
    const tool = useMeasureTool('point')
    tool.start()
    tool.add({ ...p(1), attributes: { classification: 2 } })
    tool.add({ ...p(5), attributes: { classification: 6, intensity: 10 } })
    expect(tool.point.value).toEqual({ ...p(5), attributes: { classification: 6, intensity: 10 } })
    expect(tool.finished.value).toBe(true)
    expect(tool.savable.value).toBe(true)
  })

  it('distance: add, undo, finish, then a pick starts over', () => {
    const tool = useMeasureTool('distance')
    tool.start()
    tool.add(p(0))
    expect(tool.finish()).toBe(false)
    tool.add(p(3, 4))
    tool.add(p(3, 4)) // the same point twice (a double click) is one vertex
    tool.add(p(6, 8))
    expect(tool.vertices.value).toHaveLength(3)
    tool.undo()
    expect(tool.polyline.value?.length2d).toBe(5)
    expect(tool.finish()).toBe(true)
    expect(tool.savable.value).toBe(true)
    expect(tool.canFinish.value).toBe(false)
    tool.add(p(100))
    expect(tool.vertices.value).toEqual([p(100)])
    expect(tool.finished.value).toBe(false)
  })

  it('area: needs three corners and no crossing edges to be saved', () => {
    const tool = useMeasureTool('area')
    tool.start()
    tool.add(p(0, 0))
    tool.add(p(4, 0))
    expect(tool.polygon.value).toBeNull()
    tool.add(p(4, 3))
    expect(tool.polygon.value?.area).toBe(6)
    tool.finish()
    expect(tool.savable.value).toBe(true)

    tool.add(p(0, 0))
    tool.add(p(4, 4))
    tool.add(p(4, 0))
    tool.add(p(0, 4))
    tool.finish()
    expect(tool.polygon.value?.selfIntersecting).toBe(true)
    expect(tool.savable.value).toBe(false)
  })

  it('Esc clears the measurement, then turns the tool off', () => {
    const tool = useMeasureTool()
    tool.start()
    tool.add(p(1))
    expect(tool.escape()).toBe('cleared')
    expect(tool.active.value).toBe(true)
    expect(tool.escape()).toBe('stopped')
    expect(tool.active.value).toBe(false)
  })

  it('changing the mode clears the measurement and a mode can start the tool', () => {
    const tool = useMeasureTool('distance')
    tool.start('area')
    expect(tool.mode.value).toBe('area')
    tool.add(p(1))
    tool.setMode('point')
    expect(tool.vertices.value).toEqual([])
  })

  it('refuses non-finite picks', () => {
    const tool = useMeasureTool()
    tool.start()
    expect(tool.add(p(Number.NaN))).toBe(false)
    expect(tool.vertices.value).toEqual([])
  })
})
