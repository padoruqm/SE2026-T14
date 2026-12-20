export type ColorMode = 'rgb' | 'elevation' | 'intensity' | 'classification'

/** One point attribute as Potree reports it; `min` and `max` hold one value per channel. */
export interface PointAttributeInfo {
  name: string
  min: number[]
  max: number[]
}

export const COLOR_MODE_OPTIONS: readonly { value: ColorMode; label: string }[] = [
  { value: 'rgb', label: 'RGB' },
  { value: 'elevation', label: 'Elevation' },
  { value: 'intensity', label: 'Intensity' },
  { value: 'classification', label: 'Classification' },
]

// Potree calls the `rgb` attribute `rgba`.
function hasAttribute(attributes: PointAttributeInfo[], ...names: string[]): boolean {
  return attributes.some((attribute) => names.includes(attribute.name))
}

/**
 * Point clouds without colour (such as NSW LiDAR) still carry an `rgb` attribute
 * whose range is all zero, so the values decide, not the attribute's presence.
 */
export function hasUsableRgb(attributes: PointAttributeInfo[]): boolean {
  return attributes.some(
    (attribute) =>
      (attribute.name === 'rgba' || attribute.name === 'rgb') &&
      attribute.max.some((value) => value > 0),
  )
}

/** The range in the metadata is not reliable, so this only rules out a constant value. */
function hasVaryingClassification(attributes: PointAttributeInfo[]): boolean {
  return attributes.some(
    (attribute) =>
      attribute.name === 'classification' &&
      attribute.max.some((max, channel) => max > (attribute.min[channel] ?? max)),
  )
}

export function disabledColorModes(attributes: PointAttributeInfo[]): ColorMode[] {
  const disabled: ColorMode[] = []
  if (!hasUsableRgb(attributes)) disabled.push('rgb')
  if (!hasAttribute(attributes, 'intensity')) disabled.push('intensity')
  if (!hasAttribute(attributes, 'classification')) disabled.push('classification')
  return disabled
}

export function selectDefaultColorMode(attributes: PointAttributeInfo[]): ColorMode {
  if (hasUsableRgb(attributes)) return 'rgb'
  return hasVaryingClassification(attributes) ? 'classification' : 'elevation'
}
