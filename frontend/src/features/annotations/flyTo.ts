import L from '@/features/map/leaflet'

import type { Annotation } from './api'

export const FOCUS_ZOOM = 16
/** Closest zoom when fitting a measured shape (the basemaps stop around 19). */
export const SHAPE_MAX_ZOOM = 18

/**
 * Flies to an annotation at street zoom or closer. With `coveredBottom` (the height in pixels of
 * a bottom sheet over the map) the annotation lands just above the sheet, leaving room for its
 * popup in the part of the map that can be seen.
 */
export function flyToAnnotation(
  map: L.Map,
  annotation: Pick<Annotation, 'lon' | 'lat'> & Partial<Pick<Annotation, 'lonlat'>>,
  coveredBottom = 0,
): void {
  let zoom = Math.max(map.getZoom(), FOCUS_ZOOM)
  let target = L.latLng(annotation.lat, annotation.lon)
  // A measured line or polygon: the whole shape in view, as close as street zoom allows.
  if (annotation.lonlat && annotation.lonlat.length > 1) {
    const bounds = L.latLngBounds(annotation.lonlat.map(([lon, lat]) => L.latLng(lat, lon)))
    // Under a bottom sheet only part of the map shows: one zoom level out.
    const fit = map.getBoundsZoom(bounds.pad(0.4)) - (coveredBottom ? 1 : 0)
    zoom = Math.min(SHAPE_MAX_ZOOM, Math.max(FOCUS_ZOOM, fit))
    target = bounds.getCenter()
  }
  const height = map.getSize().y
  const shift = coveredBottom > 0 ? height / 2 - (height - coveredBottom - 8) : 0
  const center = shift ? map.unproject(map.project(target, zoom).add([0, shift]), zoom) : target
  map.flyTo(center, zoom, { duration: 0.6 })
}
