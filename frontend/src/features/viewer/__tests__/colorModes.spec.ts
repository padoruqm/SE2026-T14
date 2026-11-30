import { describe, expect, it } from 'vitest'

import {
  disabledColorModes,
  hasUsableRgb,
  selectDefaultColorMode,
  type PointAttributeInfo,
} from '../colorModes'

const position: PointAttributeInfo = { name: 'position', min: [0, 0, 0], max: [10, 10, 10] }
const intensity: PointAttributeInfo = { name: 'intensity', min: [0], max: [255] }
const zeroRgb: PointAttributeInfo = { name: 'rgba', min: [0, 0, 0], max: [0, 0, 0] }
const realRgb: PointAttributeInfo = { name: 'rgba', min: [0, 0, 0], max: [65535, 40000, 12000] }

describe('hasUsableRgb', () => {
  it('is false when the rgb attribute only holds zeros', () => {
    expect(hasUsableRgb([position, zeroRgb])).toBe(false)
  })

  it('is true when any channel has a value above zero', () => {
    expect(hasUsableRgb([position, realRgb])).toBe(true)
    expect(hasUsableRgb([{ ...zeroRgb, max: [0, 0, 3] }])).toBe(true)
  })

  it('is false when there is no rgb attribute', () => {
    expect(hasUsableRgb([position, intensity])).toBe(false)
    expect(hasUsableRgb([])).toBe(false)
  })

  it('accepts the attribute under its metadata name too', () => {
    expect(hasUsableRgb([{ ...realRgb, name: 'rgb' }])).toBe(true)
  })
})

describe('selectDefaultColorMode', () => {
  it('keeps RGB for a point cloud with colour', () => {
    expect(selectDefaultColorMode([position, intensity, realRgb])).toBe('rgb')
  })

  it('starts in elevation when the rgb attribute is all zero', () => {
    expect(selectDefaultColorMode([position, intensity, zeroRgb])).toBe('elevation')
  })

  it('starts in elevation when there is no rgb attribute', () => {
    expect(selectDefaultColorMode([position])).toBe('elevation')
  })
})

describe('disabledColorModes', () => {
  it('disables RGB when it holds no colour', () => {
    expect(disabledColorModes([position, intensity, zeroRgb])).toEqual(['rgb'])
  })

  it('disables intensity when the attribute is missing', () => {
    expect(disabledColorModes([position, realRgb])).toEqual(['intensity'])
  })

  it('disables nothing when everything is there', () => {
    expect(disabledColorModes([position, intensity, realRgb])).toEqual([])
  })
})
