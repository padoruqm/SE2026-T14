/**
 * Colour ramps for colouring by elevation, as evenly spaced stops (low to high). Potree's
 * material takes `[position, colour]` steps; `potreeGradient` builds them once per ramp.
 */
export type ColorRamp =
  | 'spectral'
  | 'viridis'
  | 'inferno'
  | 'plasma'
  | 'magma'
  | 'turbo'
  | 'topo-land'
  | 'terrain'
  | 'rainbow'
  | 'grayscale'

export const COLOR_RAMPS: readonly { id: ColorRamp; label: string; stops: readonly string[] }[] = [
  {
    id: 'spectral',
    label: 'Spectral',
    stops: [
      '#5e4fa2',
      '#3288bd',
      '#66c2a5',
      '#abdda4',
      '#e6f598',
      '#ffffbf',
      '#fee08b',
      '#fdae61',
      '#f46d43',
      '#d53e4f',
      '#9e0142',
    ],
  },
  {
    id: 'viridis',
    label: 'Viridis',
    stops: [
      '#440154',
      '#482878',
      '#3e4989',
      '#31688e',
      '#26828e',
      '#1f9e89',
      '#35b779',
      '#6ece58',
      '#b5de2b',
      '#fde725',
    ],
  },
  {
    id: 'inferno',
    label: 'Inferno',
    stops: [
      '#000004',
      '#1b0c41',
      '#4a0c6b',
      '#781c6d',
      '#a52c60',
      '#cf4446',
      '#ed6925',
      '#fb9b06',
      '#f7d13d',
      '#fcffa4',
    ],
  },
  {
    id: 'plasma',
    label: 'Plasma',
    stops: [
      '#0d0887',
      '#46039f',
      '#7201a8',
      '#9c179e',
      '#bd3786',
      '#d8576b',
      '#ed7953',
      '#fb9f3a',
      '#fdca26',
      '#f0f921',
    ],
  },
  {
    id: 'magma',
    label: 'Magma',
    stops: [
      '#000004',
      '#180f3d',
      '#440f76',
      '#721f81',
      '#9e2f7f',
      '#cd4071',
      '#f1605d',
      '#fd9668',
      '#feca8d',
      '#fcfdbf',
    ],
  },
  {
    id: 'turbo',
    label: 'Turbo',
    stops: [
      '#30123b',
      '#4145ab',
      '#4675ed',
      '#39a2fc',
      '#1bcfd4',
      '#24eca6',
      '#61fc6c',
      '#a4fc3b',
      '#d1e834',
      '#f3c63a',
      '#fe9b2d',
      '#f36315',
      '#d93806',
      '#b11901',
      '#7a0403',
    ],
  },
  {
    // Land only, like a topographic map: lowland greens, tan, browns, snowy peaks.
    id: 'topo-land',
    label: 'Topo (land)',
    stops: [
      '#0f6b3a',
      '#3d8c40',
      '#8cb850',
      '#d6d68a',
      '#e8c98a',
      '#c99a5b',
      '#9a6b3f',
      '#6e4a2e',
      '#b8a99a',
      '#f7f7f7',
    ],
  },
  {
    // With water below: deep blue, shallows, then the land colours.
    id: 'terrain',
    label: 'Terrain (with water)',
    stops: [
      '#333399',
      '#0294fa',
      '#00c87d',
      '#80e086',
      '#fefe98',
      '#cbb478',
      '#97735a',
      '#c9b9b4',
      '#ffffff',
    ],
  },
  {
    id: 'rainbow',
    label: 'Rainbow',
    stops: [
      '#4400ff',
      '#0077ff',
      '#00ffff',
      '#00ff55',
      '#bbff00',
      '#ffff00',
      '#ffaa00',
      '#ff4400',
      '#ff0000',
    ],
  },
  { id: 'grayscale', label: 'Grayscale', stops: ['#000000', '#ffffff'] },
]

export const DEFAULT_COLOR_RAMP: ColorRamp = 'spectral'

export function colorRamp(id: ColorRamp | null | undefined) {
  return COLOR_RAMPS.find((ramp) => ramp.id === id) ?? COLOR_RAMPS[0]!
}

export function nextColorRamp(id: ColorRamp | null | undefined, step: 1 | -1 = 1): ColorRamp {
  const index = COLOR_RAMPS.findIndex((ramp) => ramp.id === colorRamp(id).id)
  return COLOR_RAMPS[(index + step + COLOR_RAMPS.length) % COLOR_RAMPS.length]!.id
}

/** A CSS gradient of the ramp, for swatches. */
export function rampCss(id: ColorRamp): string {
  return `linear-gradient(90deg, ${colorRamp(id).stops.join(', ')})`
}

type PotreeStep = [number, { getHexString(): string }]
const gradients = new Map<ColorRamp, PotreeStep[]>()

/**
 * The ramp as Potree's material wants it. The same array every time: Potree rebuilds its
 * gradient texture only when it is given a different one.
 */
export function potreeGradient(id: ColorRamp): PotreeStep[] {
  const ramp = colorRamp(id)
  let steps = gradients.get(ramp.id)
  if (!steps) {
    const last = ramp.stops.length - 1
    steps = ramp.stops.map((hex, index) => [index / last, { getHexString: () => hex.slice(1) }])
    gradients.set(ramp.id, steps)
  }
  return steps
}
