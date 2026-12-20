import type { Annotation } from './api'

/** Six decimals of a degree is about 0.1 m. */
export function formatLonLat(lon: number, lat: number): string {
  return `${lon.toFixed(6)}, ${lat.toFixed(6)}`
}

/** Projected metres to the centimetre; small values (degrees of a geographic CRS) to 1e-6. */
function formatCoordinate(value: number): string {
  if (!Number.isFinite(value)) return '?'
  return value.toFixed(Math.abs(value) < 1000 ? 6 : 2)
}

export function formatXy(annotation: Pick<Annotation, 'x' | 'y'>): string {
  return `${formatCoordinate(annotation.x)}, ${formatCoordinate(annotation.y)}`
}

export function formatZ(z: number | null): string {
  return z === null ? 'not set' : z.toFixed(2)
}

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export function formatDate(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : dateFormat.format(date)
}

const KIND_LABELS = { point: 'Point', line: 'Distance', polygon: 'Area' } as const

export function kindLabel(kind: Annotation['kind']): string {
  return KIND_LABELS[kind] ?? 'Point'
}

const grouped = (value: number, digits: number) =>
  value.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })

/** The headline value of a measurement: the 3D length (horizontal without heights) or the area. */
export function measurementSummary(annotation: Annotation): string | null {
  const m = annotation.measurements
  if (!m || annotation.kind === 'point') return null
  if (annotation.kind === 'polygon')
    return m.area === null ? null : `${grouped(m.area, 1)} ${m.unit}²`
  const length = m.length3d ?? m.length2d
  if (length === null) return null
  return `${grouped(length, 2)} ${m.unit}${m.length3d === null ? ' horiz.' : ''}`
}

/** Every measured value as (label, text), for details cards and popups. */
export function measurementRows(annotation: Annotation): [string, string][] {
  const m = annotation.measurements
  if (!m || annotation.kind === 'point') return []
  const length = (value: number | null) =>
    value === null ? 'no heights' : `${grouped(value, 2)} ${m.unit}`
  if (annotation.kind === 'polygon') {
    return [
      ['Area (horizontal)', m.area === null ? '?' : `${grouped(m.area, 1)} ${m.unit}²`],
      ['Perimeter (horizontal)', length(m.perimeter)],
      ['Perimeter (3D)', length(m.perimeter3d)],
      ['Vertices', String(m.vertexCount)],
    ]
  }
  const rows: [string, string][] = [
    ['Length (3D)', length(m.length3d)],
    ['Length (horizontal)', length(m.length2d)],
  ]
  if (m.heightDiff !== null) {
    rows.push([
      'Height difference',
      `${m.heightDiff < 0 ? '−' : '+'}${grouped(Math.abs(m.heightDiff), 2)} ${m.unit}`,
    ])
  }
  rows.push(['Segments', String(m.segments?.length ?? m.vertexCount - 1)])
  return rows
}
