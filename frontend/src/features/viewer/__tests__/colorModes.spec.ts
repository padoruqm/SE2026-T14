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
const classification: PointAttributeInfo = { name: 'classification', min: [1], max: [12] }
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
  it('starts in classification when there is no colour but the classes vary', () => {
    expect(selectDefaultColorMode([position, intensity, classification, zeroRgb])).toBe(
      'classification',
    )
    expect(selectDefaultColorMode([position, classification])).toBe('classification')
  })

  it('prefers RGB over classification when there is colour', () => {
    expect(selectDefaultColorMode([position, classification, realRgb])).toBe('rgb')
  })

  it('starts in elevation when the classification is constant', () => {
    const constant = { ...classification, min: [1], max: [1] }

    expect(selectDefaultColorMode([position, constant, zeroRgb])).toBe('elevation')
  })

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
    expect(disabledColorModes([position, intensity, classification, zeroRgb])).toEqual(['rgb'])
  })

  it('disables intensity and classification when the attributes are missing', () => {
    expect(disabledColorModes([position, realRgb])).toEqual(['intensity', 'classification'])
  })

  it('disables nothing when everything is there', () => {
    expect(disabledColorModes([position, intensity, classification, realRgb])).toEqual([])
  })
})
