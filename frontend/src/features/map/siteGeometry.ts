import type { LonLat } from './types'

export interface LatLngLike {
  lat: number
  lng: number
}

/** Sites are meant to stay under about 5 km2, so the dialog warns above this. */
export const SITE_AREA_WARNING_KM2 = 5

/** Wraps a longitude into [-180, 180) so a map panned across the antimeridian stays valid. */
function wrapLongitude(lng: number): number {
  return ((((lng + 180) % 360) + 360) % 360) - 180
}

function round(value: number): number {
  return Math.round(value * 1e7) / 1e7
}

/**
 * Converts the corners of a drawn rectangle into the API payload polygon:
 * four distinct [lon, lat] vertices, south-west first and counter-clockwise.
 * Returns null for a rectangle with no area.
 */
export function rectangleToPolygon(corners: LatLngLike[]): LonLat[] | null {
  if (corners.length < 3) return null
  const lngs = corners.map((corner) => wrapLongitude(corner.lng))
  const lats = corners.map((corner) => Math.max(-90, Math.min(90, corner.lat)))
  const west = round(Math.min(...lngs))
  const east = round(Math.max(...lngs))
  const south = round(Math.min(...lats))
  const north = round(Math.max(...lats))
  if (east <= west || north <= south) return null
  return [
    [west, south],
    [east, south],
    [east, north],
    [west, north],
  ]
}

/** Approximate area of a small WGS84 rectangle in km2 (equirectangular, fine under 100 km). */
export function polygonAreaKm2(polygon: LonLat[]): number {
  const lngs = polygon.map(([lng]) => lng)
  const lats = polygon.map(([, lat]) => lat)
  const width = Math.max(...lngs) - Math.min(...lngs)
  const height = Math.max(...lats) - Math.min(...lats)
  const midLat = (Math.max(...lats) + Math.min(...lats)) / 2
  return width * 111.32 * Math.cos((midLat * Math.PI) / 180) * (height * 110.574)
}
