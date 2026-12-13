export type SiteStatus = 'empty' | 'building' | 'ready' | 'stale' | 'failed'

/** [longitude, latitude] in WGS84, the GeoJSON order. */
export type LonLat = [number, number]

/** Share of the smaller of two tiles that they have in common, from 0 to 1. */
export interface TileOverlap {
  id: string
  fraction: number
}

export interface TileProperties {
  kind: 'tile'
  id: string
  name: string
  pointCount: number
  sizeBytes?: number
  /** The tile's own CRS, for example `EPSG:28356`; null when the server did not say. */
  crs: string | null
  /** False when the tile's CRS differs from the project's (the default layer's). */
  crsMatchesProject: boolean
  layerId: string | null
  layerLabel: string | null
  inDefaultLayer: boolean
  overlaps: TileOverlap[]
}

/** One survey: tiles that tile the ground without overlapping. The polygon is their bounding box. */
export interface LayerProperties {
  kind: 'layer'
  id: string
  name: string
  tileCount: number
  pointCount: number
  crs: string | null
  areaKm2: number
  isDefault: boolean
}

export interface SiteProperties {
  kind: 'site'
  id: string
  name: string
  status: SiteStatus
  /** The survey layer the site is built from; null when an older server did not say. */
  layerId: string | null
  /** Points of the last build; null before the first one. */
  pointCount: number | null
}

export type FootprintProperties = TileProperties | LayerProperties | SiteProperties

export interface FootprintFeature {
  type: 'Feature'
  geometry: { type: 'Polygon'; coordinates: LonLat[][] }
  properties: FootprintProperties
}

export interface FootprintCollection {
  type: 'FeatureCollection'
  features: FootprintFeature[]
}

export interface Limits {
  maxUploadBytes: number
}

export interface SiteInput {
  name: string
  polygon: LonLat[]
  /** The active survey layer; the server takes the default layer when this is null. */
  layerId: string | null
}

export interface Site {
  id: string
  name: string
  status: SiteStatus
}

export interface Tile {
  id: string
  filename: string
  pointCount: number
  sizeBytes: number
  crs?: string | null
  crsMatchesProject?: boolean
  layerId?: string | null
  layerLabel?: string | null
}
