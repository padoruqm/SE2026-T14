import type L from '@/features/map/leaflet'

export { SITE_COLORS } from '@/features/map/siteStyle'
export { tileCode } from '@/features/map/format'

/** Inspected local files, not uploaded yet. */
export const PENDING_COLOR = '#ff4fd8'

/** The dark line under an outline that keeps it legible on OSM and on imagery. */
export const haloStyle = (weight: number): L.PolylineOptions => ({
  color: '#0b0f14',
  weight: weight + 3,
  opacity: 0.55,
  fill: false,
  interactive: false,
})

export const ringToLatLngs = (ring: readonly (readonly number[])[]): L.LatLngTuple[] =>
  ring.map(([lon, lat]) => [lat!, lon!] as L.LatLngTuple)

/** Ray casting on `[lon, lat]` rings. */
export function ringContains(ring: readonly (readonly number[])[], lon: number, lat: number) {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i] as [number, number]
    const [xj, yj] = ring[j] as [number, number]
    if (yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}
