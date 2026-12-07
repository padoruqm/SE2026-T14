import L from './leaflet'
import './baseMap.css'

/**
 * The base map shared by every Leaflet map of the app (project map, annotation viewer, export
 * map, and later the explore map): the two base layers, fine zoom and seamless tiles.
 */
export type BaseLayerId = 'osm' | 'esri'

export const BASE_LAYERS: Record<
  BaseLayerId,
  { label: string; url: string; attribution: string; maxZoom: number }
> = {
  osm: {
    label: 'OpenStreetMap',
    url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
    maxZoom: 19,
  },
  esri: {
    label: 'Esri World Imagery',
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
    attribution:
      'Tiles &copy; Esri &mdash; Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community',
    maxZoom: 19,
  },
}

/**
 * Fine zoom for every Leaflet map of the app: quarter levels, half a level per +/- (buttons and
 * keyboard), and about half a level per mouse-wheel notch (Leaflet turns the wheel delta into a
 * zoom change, then rounds it up to `zoomSnap`).
 */
export const ZOOM_OPTIONS: L.MapOptions = {
  zoomSnap: 0.25,
  zoomDelta: 0.5,
  wheelPxPerZoomLevel: 150,
  wheelDebounceTime: 60,
}

/** Pixels each base-map tile is drawn larger than its slot. */
export const TILE_OVERLAP_PX = 1

type InitTile = (this: L.GridLayer, tile: HTMLElement) => void
const initTile = (L.GridLayer.prototype as unknown as { _initTile: InitTile })._initTile

/**
 * A tile layer without seams at fractional zoom. Leaflet scales the tile container with a CSS
 * transform, so tile edges land between device pixels and the background shows through as thin
 * lines (they looked like footprint outlines). Each tile is drawn one pixel larger than its slot
 * and covers the edge of its neighbour; the overlap is a single pixel of the same imagery.
 */
const SeamlessTileLayer = L.TileLayer.extend({
  _initTile(this: L.GridLayer, tile: HTMLElement) {
    initTile.call(this, tile)
    const size = this.getTileSize()
    tile.style.width = `${size.x + TILE_OVERLAP_PX}px`
    tile.style.height = `${size.y + TILE_OVERLAP_PX}px`
  },
}) as unknown as new (url: string, options?: L.TileLayerOptions) => L.TileLayer

export function seamlessTileLayer(url: string, options?: L.TileLayerOptions): L.TileLayer {
  return new SeamlessTileLayer(url, { ...options, className: 'lz-seamless' })
}

/** The tile layer of a base map, seamless at fractional zoom. */
export function baseTileLayer(id: BaseLayerId): L.TileLayer {
  const base = BASE_LAYERS[id]
  return seamlessTileLayer(base.url, { attribution: base.attribution, maxZoom: base.maxZoom })
}

/**
 * A Leaflet map with the app's zoom settings and attribution prefix, centred on the world. The
 * caller adds the base layer (`baseTileLayer`) and its own overlays, and removes the map.
 */
export function createBaseMap(element: HTMLElement, options: L.MapOptions = {}): L.Map {
  const map = L.map(element, {
    ...ZOOM_OPTIONS,
    zoomControl: true,
    worldCopyJump: true,
    ...options,
  })
  map.setView([20, 0], 2)
  map.attributionControl.setPrefix(
    '<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>',
  )
  return map
}
