import { computed, ref, type Ref } from 'vue'

import { formatBytes, formatExactCount } from './format'
import type { FootprintCollection, LayerProperties, TileProperties } from './types'

/** A survey as the panel and the map show it: the layer feature plus its tiles. */
export interface LayerGroup {
  id: string
  label: string
  tiles: TileProperties[]
  tileCount: number
  pointCount: number
  bytes: number
  crs: string | null
  areaKm2: number
  isDefault: boolean
  /** The layer's CRS is not the project CRS (the default layer's). */
  crsDiffers: boolean
  /** Labels of the other layers whose tiles overlap this layer's tiles. */
  overlapsLabels: string[]
}

export interface OverlapWithOtherLayer {
  tile: TileProperties
  layerLabel: string
  fraction: number
}

const NO_LAYER_ID = 'layer_none'

const KNOWN_CRS: Record<string, string> = {
  'EPSG:28356': 'GDA94',
  'EPSG:7856': 'GDA2020',
  'EPSG:2193': 'NZTM2000',
}

/** `EPSG:7856` becomes `GDA2020 / EPSG:7856` when the datum is a well known one. */
export function describeCrs(crs: string | null): string {
  if (!crs) return 'unknown CRS'
  const name = KNOWN_CRS[crs.toUpperCase()]
  return name ? `${name} / ${crs}` : crs
}

export function groupLayers(collection: FootprintCollection): LayerGroup[] {
  const tiles: TileProperties[] = []
  const layers = new Map<string, LayerProperties>()
  for (const { properties } of collection.features) {
    if (properties.kind === 'tile') tiles.push(properties)
    else if (properties.kind === 'layer') layers.set(properties.id, properties)
  }

  // A layer feature with no tile can only be stale; the map has nothing to show for it.
  const byLayer = new Map<string, TileProperties[]>()
  for (const tile of tiles) {
    const key = tile.layerId ?? NO_LAYER_ID
    const members = byLayer.get(key)
    if (members) members.push(tile)
    else byLayer.set(key, [tile])
  }
  const tileById = new Map(tiles.map((tile) => [tile.id, tile]))

  const groups = [...byLayer.entries()].map(([id, members]): LayerGroup => {
    const layer = layers.get(id)
    const first = members[0]
    const others = new Set<string>()
    for (const tile of members) {
      for (const overlap of tile.overlaps) {
        const other = tileById.get(overlap.id)
        if (other && (other.layerId ?? NO_LAYER_ID) !== id) {
          others.add(other.layerLabel ?? 'another survey')
        }
      }
    }
    return {
      id,
      label: layer?.name ?? first?.layerLabel ?? 'Tiles',
      tiles: members,
      tileCount: layer?.tileCount ?? members.length,
      pointCount: layer?.pointCount ?? members.reduce((sum, tile) => sum + tile.pointCount, 0),
      bytes: members.reduce((sum, tile) => sum + (tile.sizeBytes ?? 0), 0),
      crs: layer?.crs ?? first?.crs ?? null,
      areaKm2: layer?.areaKm2 ?? 0,
      isDefault: layer?.isDefault ?? first?.inDefaultLayer ?? false,
      crsDiffers: false,
      overlapsLabels: [...others].sort(),
    }
  })

  const projectCrs = groups.find((group) => group.isDefault)?.crs ?? null
  for (const group of groups) {
    group.crsDiffers =
      group.tiles.some((tile) => !tile.crsMatchesProject) ||
      (projectCrs !== null && group.crs !== null && group.crs !== projectCrs)
  }
  // The default survey first, then the biggest, so the order does not depend on upload order.
  return groups.sort(
    (a, b) =>
      Number(b.isDefault) - Number(a.isDefault) ||
      b.areaKm2 - a.areaKm2 ||
      a.label.localeCompare(b.label),
  )
}

export function projectCrsOf(groups: readonly LayerGroup[]): string | null {
  return (groups.find((group) => group.isDefault) ?? groups[0])?.crs ?? null
}

/** The chosen layer while it exists; otherwise the default one, otherwise the first. */
export function resolveActiveLayer(
  groups: readonly LayerGroup[],
  chosen: string | null,
): string | null {
  if (chosen && groups.some((group) => group.id === chosen)) return chosen
  return (groups.find((group) => group.isDefault) ?? groups[0])?.id ?? null
}

export function layerNotice(groups: readonly LayerGroup[], activeId: string | null): string | null {
  if (groups.length < 2) return null
  const active = groups.find((group) => group.id === activeId)
  return `This project has ${groups.length} surveys that overlap. Sites use one survey at a time: ${active?.label ?? 'none selected'}.`
}

/** Overlaps of a tile with tiles of other layers, biggest first. */
export function overlapsWithOtherLayers(
  tile: TileProperties,
  tileById: ReadonlyMap<string, TileProperties>,
): OverlapWithOtherLayer[] {
  const found: OverlapWithOtherLayer[] = []
  for (const overlap of tile.overlaps) {
    const other = tileById.get(overlap.id)
    if (!other || other.layerId === tile.layerId) continue
    found.push({
      tile: other,
      layerLabel: other.layerLabel ?? 'another survey',
      fraction: overlap.fraction,
    })
  }
  return found.sort((a, b) => b.fraction - a.fraction)
}

export function formatPercent(fraction: number): string {
  const percent = fraction * 100
  if (percent >= 99.5) return '100%'
  return percent < 1 ? '<1%' : `${Math.round(percent)}%`
}

export interface TooltipModel {
  title: string
  lines: string[]
  /** Set when the tile's CRS differs from the project's. */
  warning: string | null
  overlaps: string[]
}

const MAX_TOOLTIP_OVERLAPS = 3

export function tileTooltip(
  tile: TileProperties,
  context: {
    projectCrs: string | null
    activeId: string | null
    tileById: ReadonlyMap<string, TileProperties>
  },
): TooltipModel {
  const layerId = tile.layerId ?? NO_LAYER_ID
  const lines = [
    `${formatExactCount(tile.pointCount)} points${
      tile.sizeBytes != null ? ` · ${formatBytes(tile.sizeBytes)}` : ''
    }`,
  ]
  if (tile.layerLabel) {
    const tags = [
      ...(tile.inDefaultLayer ? ['default'] : []),
      ...(layerId === context.activeId ? ['active'] : []),
    ]
    lines.push(`Survey: ${tile.layerLabel}${tags.length ? ` (${tags.join(', ')})` : ''}`)
  }
  if (tile.crs) lines.push(`CRS: ${describeCrs(tile.crs)}`)

  const warning = tile.crsMatchesProject
    ? null
    : `${describeCrs(tile.crs)}, differs from project ${context.projectCrs ?? 'CRS'}; only sites drawn on its own survey use it.`

  const found = overlapsWithOtherLayers(tile, context.tileById)
  const overlaps = found
    .slice(0, MAX_TOOLTIP_OVERLAPS)
    .map((item) => `${formatPercent(item.fraction)} with ${item.tile.name} (${item.layerLabel})`)
  if (found.length > MAX_TOOLTIP_OVERLAPS) {
    overlaps.push(`and ${found.length - MAX_TOOLTIP_OVERLAPS} more`)
  }
  return { title: tile.name, lines, warning, overlaps }
}

/** The layer state shared by the map and the panel. */
export function useLayers(collection: Ref<FootprintCollection>) {
  const chosen = ref<string | null>(null)
  const groups = computed(() => groupLayers(collection.value))
  const activeId = computed(() => resolveActiveLayer(groups.value, chosen.value))
  const active = computed(() => groups.value.find((group) => group.id === activeId.value) ?? null)
  const projectCrs = computed(() => projectCrsOf(groups.value))
  const notice = computed(() => layerNotice(groups.value, activeId.value))
  const tileById = computed(
    () => new Map(groups.value.flatMap((group) => group.tiles).map((tile) => [tile.id, tile])),
  )
  const select = (id: string) => (chosen.value = id)
  return { groups, activeId, active, projectCrs, notice, tileById, select }
}
