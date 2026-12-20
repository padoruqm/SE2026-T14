import { describe, expect, it } from 'vitest'

import { formatArea, formatBytes, formatExactCount, formatPointCount } from '../format'

describe('format', () => {
  it('formats byte sizes', () => {
    expect(formatBytes(0)).toBe('0 B')
    expect(formatBytes(1536)).toBe('1.50 KB')
    expect(formatBytes(24 * 1024 ** 2)).toBe('24.0 MB')
    expect(formatBytes(2 * 1024 ** 3)).toBe('2.00 GB')
    expect(formatBytes(-1)).toBe('-')
  })

  it('formats point counts', () => {
    expect(formatPointCount(950)).toBe('950')
    expect(formatPointCount(2_400_000)).toBe('2.4 M')
    expect(formatPointCount(29_104_512)).toBe('29.1 M')
    expect(formatExactCount(29104512)).toBe('29,104,512')
  })

  it('formats areas', () => {
    expect(formatArea(0.004)).toBe('4000 m²')
    expect(formatArea(3.456)).toBe('3.46 km²')
    expect(formatArea(12.34)).toBe('12.3 km²')
  })
})
