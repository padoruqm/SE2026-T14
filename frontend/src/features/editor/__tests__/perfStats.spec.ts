import { describe, expect, it } from 'vitest'

import { budgetFill, createFpsMeter, formatFps, formatHeap, readHeap } from '../perfStats'

describe('createFpsMeter', () => {
  it('reports 0 until two frames have been seen', () => {
    const meter = createFpsMeter()
    expect(meter.fps()).toBe(0)
    meter.tick(0)
    expect(meter.fps()).toBe(0)
  })

  it('computes frames per second from the frames in the window', () => {
    const meter = createFpsMeter()
    for (let frame = 0; frame <= 30; frame++) meter.tick(frame * 20)
    expect(meter.fps()).toBeCloseTo(50, 5)
  })

  it('forgets frames older than the window', () => {
    const meter = createFpsMeter(1000)
    for (let frame = 0; frame < 20; frame++) meter.tick(frame * 10)
    for (let frame = 0; frame <= 4; frame++) meter.tick(5000 + frame * 100)
    expect(meter.fps()).toBeCloseTo(10, 5)
  })

  it('starts again after reset', () => {
    const meter = createFpsMeter()
    meter.tick(0)
    meter.tick(100)
    meter.reset()
    expect(meter.fps()).toBe(0)
  })
})

describe('heap and formatting', () => {
  it('reads performance.memory when it exists', () => {
    const heap = readHeap({
      memory: { usedJSHeapSize: 50 * 1048576, jsHeapSizeLimit: 2048 * 1048576 },
    })
    expect(formatHeap(heap)).toBe('50 / 2048 MB')
  })

  it('is n/a without performance.memory', () => {
    expect(readHeap({})).toBeNull()
    expect(formatHeap(null)).toBe('n/a')
  })

  it('formats fps and budget fill', () => {
    expect(formatFps(0)).toBe('-')
    expect(formatFps(7.46)).toBe('7.5')
    expect(formatFps(59.6)).toBe('60')
    expect(budgetFill(500, 1000)).toBe(0.5)
    expect(budgetFill(2000, 1000)).toBe(1)
    expect(budgetFill(5, 0)).toBe(0)
  })
})
