<script lang="ts">
export { BASE_LAYERS, type BaseLayerId } from './baseMap'
</script>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, shallowRef, useTemplateRef, watch } from 'vue'

import { tileTooltip } from './layers'
import L from './leaflet'
import { baseTileLayer, type BaseLayerId, ZOOM_OPTIONS } from './baseMap'
import { addFailedHatch, siteLabel, siteStyle } from './siteStyle'
import { tileCode } from './format'
import type { FootprintCollection, FootprintFeature, LonLat, TileProperties } from './types'

const props = withDefaults(
  defineProps<{
    collection: FootprintCollection
    baseLayer: BaseLayerId
    drawing?: boolean
    highlightId?: string | null
    pending?: LonLat[] | null
    /** The survey drawn in full; tiles of the other surveys are muted. */
    activeLayerId?: string | null
    /** Outline colour of the active tiles: the project's colour on the map home. */
    tileColor?: string | null
    /** While drawing a site, clicks near a tile corner land on it. */
    snap?: boolean
    /** Tiles picked for a site made of several tiles, drawn highlighted. */
    selectedTiles?: readonly string[]
    projectCrs?: string | null
  }>(),
  {
    drawing: false,
    highlightId: null,
    pending: null,
    activeLayerId: null,
    projectCrs: null,
    tileColor: null,
    snap: false,
    selectedTiles: () => [],
  },
)

const emit = defineEmits<{
  'site-click': [siteId: string]
  hover: [id: string | null]
  draw: [polygon: LonLat[]]
  'draw-end': []
}>()

const WARN_COLOR = '#ff8a3d'
const MUTED_COLOR = '#8b97a7'
// Tiles: a light outline with a dark halo (lz-tile, see baseMap.css) so they read on both the
// pale OSM map and dark imagery.
const TILE_STYLE: L.PathOptions = {
  color: '#f0f4f8',
  weight: 2,
  opacity: 1,
  fillColor: '#7dd3fc',
  fillOpacity: 0.05,
}
// Tiles of the other surveys are dashed outlines only, so they never read as the active one and
// the active tiles below them stay hoverable.
const TILE_OTHER: L.PathOptions = {
  color: MUTED_COLOR,
  weight: 2,
  opacity: 0.9,
  dashArray: '5 4',
  fill: false,
}
const TILE_CRS: L.PathOptions = {
  color: WARN_COLOR,
  weight: 2,
  opacity: 1,
  fillColor: WARN_COLOR,
  fillOpacity: 0.08,
}
const TILE_CRS_OTHER: L.PathOptions = { ...TILE_OTHER, color: WARN_COLOR, weight: 2 }
const LAYER_OUTLINE: L.PathOptions = {
  color: '#ffd24a',
  weight: 3,
  opacity: 0.95,
  fill: false,
  interactive: false,
}
const LAYER_OUTLINE_OTHER: L.PathOptions = {
  color: MUTED_COLOR,
  weight: 1.5,
  opacity: 0.6,
  dashArray: '1 6',
  fill: false,
  interactive: false,
}
const PENDING_STYLE: L.PathOptions = {
  color: '#5aa9ff',
  weight: 2,
  dashArray: '6 5',
  fillColor: '#5aa9ff',
  fillOpacity: 0.15,
}

const host = useTemplateRef('host')
let map: L.Map | null = null
let baseTiles: L.TileLayer | null = null
let tileGroup: L.FeatureGroup | null = null
let otherTileGroup: L.FeatureGroup | null = null
let outlineGroup: L.FeatureGroup | null = null
let markerGroup: L.FeatureGroup | null = null
let siteGroup: L.FeatureGroup | null = null
let pendingLayer: L.Polygon | null = null
let resizeObserver: ResizeObserver | null = null
let touchedByPerson = false
const layers = new Map<string, { layer: L.Path; kind: 'tile' | 'site'; style: L.PathOptions }>()
// Lets other features (annotations) draw on the same map.
const leafletMap = shallowRef<L.Map | null>(null)

function tooltipFor(
  tile: TileProperties,
  tileById: ReadonlyMap<string, TileProperties>,
): HTMLElement {
  const model = tileTooltip(tile, {
    projectCrs: props.projectCrs,
    activeId: props.activeLayerId,
    tileById,
  })
  const box = document.createElement('div')
  const add = (className: string, content: string, tag = 'div') => {
    const element = document.createElement(tag)
    element.className = className
    element.textContent = content
    box.append(element)
  }
  add('fp-title', model.title, 'strong')
  for (const line of model.lines) add('fp-line', line)
  if (model.warning) add('fp-warn', model.warning)
  if (model.overlaps.length) {
    add('fp-line fp-overlap-head', 'Overlaps tiles of other surveys')
    for (const line of model.overlaps) add('fp-line fp-overlap', line)
  }
  return box
}

function tileStyle(tile: TileProperties): L.PathOptions {
  const active = tile.layerId === props.activeLayerId || props.activeLayerId === null
  if (!tile.crsMatchesProject) return active ? TILE_CRS : TILE_CRS_OTHER
  if (!active) return TILE_OTHER
  return props.tileColor
    ? { ...TILE_STYLE, color: props.tileColor, fillColor: props.tileColor }
    : TILE_STYLE
}

function highlightStyle(base: L.PathOptions, kind: 'tile' | 'site'): L.PathOptions {
  if (kind === 'site') {
    return {
      ...base,
      weight: 3,
      opacity: 1,
      fillOpacity: Math.max(0.35, (base.fillOpacity ?? 0) + 0.2),
    }
  }
  return {
    ...base,
    weight: (base.weight ?? 1) + 1.5,
    opacity: 1,
    ...(base.fill === false ? {} : { fillOpacity: 0.28 }),
  }
}

function setActive(id: string | null, active: boolean): void {
  const entry = id ? layers.get(id) : undefined
  if (!entry) return
  entry.layer.setStyle(active ? highlightStyle(entry.style, entry.kind) : entry.style)
  if (active) entry.layer.bringToFront()
  siteGroup?.bringToFront()
}

function centroid(ring: LonLat[]): L.LatLngTuple {
  const points = ring.slice(0, -1)
  const n = Math.max(points.length, 1)
  return [
    points.reduce((sum, [, lat]) => sum + lat, 0) / n,
    points.reduce((sum, [lng]) => sum + lng, 0) / n,
  ]
}

function addCrsMarker(feature: FootprintFeature, tile: TileProperties, muted: boolean): void {
  const ring = feature.geometry.coordinates[0]
  if (!ring || !markerGroup) return
  const icon = L.divIcon({
    className: `fp-crs-badge${muted ? ' is-muted' : ''}`,
    html: '<span>CRS</span>',
    iconSize: [34, 18],
  })
  markerGroup.addLayer(
    L.marker(centroid(ring), {
      icon,
      interactive: false,
      keyboard: false,
      title: tile.name,
    }),
  )
}

/** A site of another survey than the active one; sites of unknown layer count as active. */
function isOtherLayer(layerId: string | null): boolean {
  return props.activeLayerId !== null && layerId !== null && layerId !== props.activeLayerId
}

// Tile codes once zoomed in enough to read them.
const LABEL_ZOOM = 13
const labelGroup = L.featureGroup()
function syncLabels(): void {
  if (!map) return
  if (map.getZoom() >= LABEL_ZOOM) labelGroup.addTo(map)
  else labelGroup.remove()
}

// What the drawn layers were built from: reloads that bring the same data leave them alone,
// so the labels do not blink.
let builtFrom = ''

/** Draw the features again; false when nothing they depend on changed. */
function buildFeatures(): boolean {
  if (!map || !tileGroup || !otherTileGroup || !outlineGroup || !markerGroup || !siteGroup)
    return false
  const key = JSON.stringify([
    props.collection.features,
    props.activeLayerId,
    props.projectCrs,
    props.tileColor,
  ])
  if (key === builtFrom) return false
  builtFrom = key
  tileGroup.clearLayers()
  labelGroup.clearLayers()
  otherTileGroup.clearLayers()
  outlineGroup.clearLayers()
  markerGroup.clearLayers()
  siteGroup.clearLayers()
  layers.clear()
  const tileById = new Map<string, TileProperties>()
  for (const { properties } of props.collection.features) {
    if (properties.kind === 'tile') tileById.set(properties.id, properties)
  }
  const solo = props.activeLayerId === null
  const layerNames = new Map<string, string>()
  for (const { properties } of props.collection.features) {
    if (properties.kind === 'layer') layerNames.set(properties.id, properties.name)
  }
  for (const feature of props.collection.features) {
    const { properties } = feature
    if (properties.kind === 'layer') {
      // The survey outline only tells surveys apart; with one survey it would just double the
      // outer tile edges (and clash with a yellow project colour).
      if (layerNames.size < 2) continue
      const isActive = properties.id === props.activeLayerId
      outlineGroup.addLayer(
        L.geoJSON(feature as never, {
          style: () => (isActive ? LAYER_OUTLINE : LAYER_OUTLINE_OTHER),
        }),
      )
      continue
    }
    const kind = properties.kind
    const mutedSite = properties.kind === 'site' && isOtherLayer(properties.layerId)
    const style =
      properties.kind === 'tile' ? tileStyle(properties) : siteStyle(properties, mutedSite)
    const layer = L.geoJSON(feature as never, { style: () => style })
    const path = layer.getLayers()[0] as L.Path | undefined
    if (!path) continue
    const id = properties.id
    layers.set(id, { layer: path, kind, style })
    path.on('mouseover', () => {
      if (!props.drawing) emit('hover', id)
    })
    path.on('mouseout', () => emit('hover', null))
    if (properties.kind === 'tile') {
      path.bindTooltip(tooltipFor(properties, tileById), { sticky: true, className: 'fp-tooltip' })
      const isActive = solo || properties.layerId === props.activeLayerId
      // A dark halo under the outline keeps it legible on light and dark base maps.
      ;(isActive ? tileGroup : otherTileGroup).addLayer(
        L.geoJSON(feature as never, {
          style: () => ({
            color: '#0b0f14',
            weight: (style.weight ?? 2) + 3,
            opacity: 0.55,
            fill: false,
            interactive: false,
          }),
        }),
      )
      ;(isActive ? tileGroup : otherTileGroup).addLayer(path)
      if (isActive) {
        L.tooltip({
          permanent: true,
          direction: 'center',
          className: 'lz-tile-label',
          interactive: false,
        })
          .setLatLng((path as L.Polygon).getBounds().getCenter())
          .setContent(tileCode(properties.name))
          .addTo(labelGroup)
      }
      if (!properties.crsMatchesProject) addCrsMarker(feature, properties, !isActive)
    } else {
      path.bindTooltip(
        siteLabel(properties, mutedSite ? layerNames.get(properties.layerId!) : null),
        {
          permanent: true,
          direction: 'center',
          className: `fp-site-label${mutedSite ? ' is-muted' : ''}`,
        },
      )
      path.on('click', () => {
        if (!props.drawing) emit('site-click', id)
      })
      siteGroup.addLayer(path)
    }
  }
  siteGroup.bringToFront()
  syncLabels()
  setActive(props.highlightId, true)
  return true
}

function boundsOf(paths: L.Layer[]): L.LatLngBounds | null {
  const bounds = L.featureGroup(paths).getBounds()
  return bounds.isValid() ? bounds : null
}

/** The extent of one survey: its layer outline, or its tiles when the server sent no outline. */
function layerBounds(layerId: string): L.LatLngBounds | null {
  const own = props.collection.features.filter(
    (feature) => feature.properties.kind === 'layer' && feature.properties.id === layerId,
  )
  const members = own.length
    ? own
    : props.collection.features.filter(
        (feature) => feature.properties.kind === 'tile' && feature.properties.layerId === layerId,
      )
  const bounds = L.latLngBounds([])
  for (const feature of members) {
    for (const [lng, lat] of feature.geometry.coordinates[0] ?? []) bounds.extend([lat, lng])
  }
  return bounds.isValid() ? bounds : null
}

function dataBounds(): L.LatLngBounds | null {
  return boundsOf([
    ...(tileGroup?.getLayers() ?? []),
    ...(otherTileGroup?.getLayers() ?? []),
    ...(siteGroup?.getLayers() ?? []),
  ])
}

function fitBounds(bounds: L.LatLngBounds | null): void {
  if (map && bounds) map.fitBounds(bounds, { padding: [16, 16], maxZoom: 17, animate: false })
}

/** Fits the active survey, or everything when no survey is known. */
function fitToData(): void {
  fitBounds((props.activeLayerId ? layerBounds(props.activeLayerId) : null) ?? dataBounds())
}

function fitToLayer(layerId: string): void {
  fitBounds(layerBounds(layerId))
}

function focusFeature(id: string): void {
  const entry = layers.get(id)
  if (!map || !entry) return
  const bounds = (entry.layer as L.Polygon).getBounds()
  map.fitBounds(bounds.pad(0.25), { maxZoom: 15 })
}

function applyBaseLayer(): void {
  if (!map) return
  baseTiles?.remove()
  baseTiles = baseTileLayer(props.baseLayer)
  baseTiles.addTo(map)
  baseTiles.bringToBack()
}

function applyPending(): void {
  pendingLayer?.remove()
  pendingLayer = null
  if (!map || !props.pending) return
  pendingLayer = L.polygon(
    props.pending.map(([lng, lat]) => [lat, lng] as L.LatLngTuple),
    { ...PENDING_STYLE, interactive: false },
  ).addTo(map)
}

// Drawing a site: two clicks give opposite corners of a rectangle on the screen, so on a
// rotated map (bearing not 0) the site is turned with it, not held to north.
let drawStart: L.Point | null = null
let drawPreview: L.Polygon | null = null

function screenRectangle(a: L.Point, b: L.Point): L.LatLng[] {
  if (!map) return []
  const corners = [a, L.point(b.x, a.y), b, L.point(a.x, b.y)]
  return corners.map((corner) => map!.containerPointToLatLng(corner))
}

// Snapping: the corner of an active tile within this many pixels replaces the cursor point.
const SNAP_PX = 14
let snapMarker: L.CircleMarker | null = null

function snapped(point: L.Point): L.Point {
  if (!props.snap || !map) return point
  let best: L.Point | null = null
  let bestDistance = SNAP_PX
  for (const feature of props.collection.features) {
    const tile = feature.properties
    if (tile.kind !== 'tile') continue
    if (props.activeLayerId && tile.layerId !== props.activeLayerId) continue
    for (const [lon, lat] of feature.geometry.coordinates[0] ?? []) {
      const corner = map.latLngToContainerPoint([lat!, lon!])
      const distance = corner.distanceTo(point)
      if (distance <= bestDistance) {
        best = corner
        bestDistance = distance
      }
    }
  }
  return best ?? point
}

function showSnap(point: L.Point | null): void {
  if (!map || !point) {
    snapMarker?.remove()
    snapMarker = null
    return
  }
  const at = map.containerPointToLatLng(point)
  if (snapMarker) snapMarker.setLatLng(at)
  else
    snapMarker = L.circleMarker(at, {
      radius: 6,
      color: '#fff',
      weight: 2,
      fillColor: '#ff4fd8',
      fillOpacity: 1,
      interactive: false,
    }).addTo(map)
}

// Tiles picked for a site of several tiles.
const selectionGroup = L.featureGroup()
function applySelection(): void {
  if (!map) return
  selectionGroup.clearLayers()
  const picked = new Set(props.selectedTiles)
  for (const feature of props.collection.features) {
    if (feature.properties.kind !== 'tile' || !picked.has(feature.properties.id)) continue
    const ring = (feature.geometry.coordinates[0] ?? []).map(
      ([lon, lat]) => [lat!, lon!] as L.LatLngTuple,
    )
    L.polygon(ring, {
      color: '#ff4fd8',
      weight: 3,
      fillColor: '#ff4fd8',
      fillOpacity: 0.25,
      interactive: false,
    }).addTo(selectionGroup)
  }
  if (!map.hasLayer(selectionGroup)) selectionGroup.addTo(map)
  selectionGroup.bringToFront()
}

function stopDrawing(): void {
  showSnap(null)
  drawStart = null
  drawPreview?.remove()
  drawPreview = null
}

function onDrawClick(event: L.LeafletMouseEvent): void {
  if (!props.drawing || !map) return
  if (!drawStart) {
    drawStart = snapped(event.containerPoint)
    return
  }
  const end = snapped(event.containerPoint)
  const start = drawStart
  stopDrawing()
  if (Math.abs(end.x - start.x) < 4 || Math.abs(end.y - start.y) < 4) {
    setTimeout(() => emit('draw-end'))
    return
  }
  const round = (value: number) => Math.round(value * 1e7) / 1e7
  const polygon = screenRectangle(start, end).map(
    (corner) => [round(corner.wrap().lng), round(corner.lat)] as LonLat,
  )
  // After the other click listeners of this click (the page's popup) have seen `drawing`.
  setTimeout(() => {
    emit('draw', polygon)
    emit('draw-end')
  })
}

function onDrawMove(event: L.LeafletMouseEvent): void {
  if (!props.drawing || !map) return
  const point = snapped(event.containerPoint)
  showSnap(point !== event.containerPoint ? point : null)
  if (!drawStart) return
  const ring = screenRectangle(drawStart, point)
  if (drawPreview) drawPreview.setLatLngs(ring)
  else drawPreview = L.polygon(ring, { ...PENDING_STYLE, interactive: false }).addTo(map)
}

/** The lowest zoom shows the whole world's height (256 px tiles), never less. */
function fitWorldHeight(): void {
  if (!map) return
  const height = map.getSize().y
  if (height <= 0) return
  map.setMinZoom(Math.max(0, Math.ceil(Math.log2(height / 256) * 4) / 4))
}

function applyDrawing(): void {
  if (!map) return
  if (!props.drawing) stopDrawing()
  host.value?.classList.toggle('is-drawing', props.drawing)
}

onMounted(() => {
  if (!host.value) return
  map = L.map(host.value, {
    ...ZOOM_OPTIONS,
    zoomControl: true,
    worldCopyJump: true,
    preferCanvas: false,
    // Paths are drawn well past the edges, so panning does not uncover clipped outlines.
    renderer: L.svg({ padding: 0.75 }),
    maxBoundsViscosity: 1,
    // Turning the map: Shift + wheel, two fingers, or the compass (a click puts north up).
    rotate: true,
    bearing: 0,
    // The page draws its own compass (MapHome).
    rotateControl: false,
    touchRotate: true,
    shiftKeyRotate: true,
    pitchDrag: false,
    touchPitch: false,
  })
  addFailedHatch(host.value)
  map.setView([20, 0], 2)
  // No grey above the poles: zooming out stops when the world fills the height.
  map.setMaxBounds(L.latLngBounds([-85.0511, -1e6], [85.0511, 1e6]))
  map.attributionControl.setPrefix(
    '<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>',
  )
  tileGroup = L.featureGroup().addTo(map)
  outlineGroup = L.featureGroup().addTo(map)
  otherTileGroup = L.featureGroup().addTo(map)
  markerGroup = L.featureGroup().addTo(map)
  map.on('zoomend', syncLabels)
  siteGroup = L.featureGroup().addTo(map)

  map.on('click', onDrawClick)
  applySelection()
  map.on('mousemove', onDrawMove)

  const markTouched = () => (touchedByPerson = true)
  for (const name of ['pointerdown', 'wheel', 'keydown']) {
    host.value.addEventListener(name, markTouched, { passive: true })
  }
  resizeObserver = new ResizeObserver(() => {
    map?.invalidateSize()
    fitWorldHeight()
  })
  resizeObserver.observe(host.value)

  fitWorldHeight()
  applyBaseLayer()
  buildFeatures()
  fitToData()
  applyPending()
  applyDrawing()
  leafletMap.value = map
})

onBeforeUnmount(() => {
  leafletMap.value = null
  resizeObserver?.disconnect()
  map?.remove()
  map = null
  layers.clear()
})

watch(
  () => props.collection,
  () => {
    const hadData = layers.size > 0
    if (!buildFeatures()) return
    // Follow tiles as they arrive until the person starts moving the map themselves.
    if (!hadData || !touchedByPerson) fitToData()
  },
)
watch(
  () => [props.activeLayerId, props.projectCrs, props.tileColor],
  () => buildFeatures(),
)
watch(() => [props.selectedTiles, props.collection], applySelection)
watch(() => props.baseLayer, applyBaseLayer)
watch(() => props.pending, applyPending)
watch(() => props.drawing, applyDrawing)
watch(
  () => props.highlightId,
  (id, previous) => {
    setActive(previous, false)
    setActive(id, true)
  },
)

defineExpose({ fitToData, fitToLayer, focusFeature, leafletMap })
</script>

<template>
  <div ref="host" class="footprint-map" data-testid="footprint-map" />
</template>

<style scoped>
.footprint-map {
  position: absolute;
  inset: 0;
  background: #0a0d12;
  font-family: var(--font-sans);
}

.footprint-map.is-drawing {
  cursor: crosshair;
}

.footprint-map :deep(.leaflet-container) {
  font: inherit;
}

.footprint-map :deep(.leaflet-interactive) {
  cursor: pointer;
}

.footprint-map.is-drawing :deep(.leaflet-interactive),
.footprint-map.is-drawing :deep(.leaflet-grab) {
  cursor: crosshair;
}

.footprint-map :deep(.leaflet-bar a) {
  border-bottom-color: var(--color-border-strong);
  background: var(--color-surface);
  color: var(--color-text);
}

.footprint-map :deep(.leaflet-bar a:hover) {
  background: var(--color-surface-hover);
}

.footprint-map :deep(.leaflet-bar) {
  border: 1px solid var(--color-border-strong);
  box-shadow: none;
}

.footprint-map :deep(.leaflet-control-attribution) {
  background: var(--color-overlay);
  color: var(--color-text-muted);
  font-size: 11px;
}

.footprint-map :deep(.leaflet-control-attribution a) {
  color: var(--color-accent);
}

.footprint-map :deep(.fp-tooltip) {
  padding: var(--space-1) var(--space-2);
  border: 1px solid var(--color-border-strong);
  background: var(--color-surface);
  box-shadow: 0 4px 12px rgb(0 0 0 / 40%);
  color: var(--color-text);
  font-size: var(--text-sm);
}

.footprint-map :deep(.fp-tooltip) {
  width: max-content;
  max-width: 26rem;
  white-space: normal;
}

.footprint-map :deep(.fp-title) {
  display: block;
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  font-weight: 600;
  overflow-wrap: anywhere;
}

.footprint-map :deep(.fp-warn) {
  margin-top: var(--space-1);
  color: #ffa766;
  font-weight: 600;
}

.footprint-map :deep(.fp-overlap-head) {
  margin-top: var(--space-1);
  color: var(--color-text-muted);
}

.footprint-map :deep(.fp-overlap) {
  font-size: var(--text-xs);
  overflow-wrap: anywhere;
}

.footprint-map :deep(.fp-crs-badge) {
  display: flex;
  align-items: center;
  justify-content: center;
  pointer-events: none;
}

.footprint-map :deep(.fp-crs-badge span) {
  padding: 0 6px;
  border: 1px solid #1a1206;
  border-radius: 999px;
  background: #ff8a3d;
  color: #1a1206;
  font-size: 10px;
  font-weight: 700;
  line-height: 16px;
  letter-spacing: 0.04em;
}

.footprint-map :deep(.fp-crs-badge.is-muted span) {
  opacity: 0.65;
}

.footprint-map :deep(.fp-tooltip.leaflet-tooltip-top::before) {
  border-top-color: var(--color-border-strong);
}

.footprint-map :deep(.fp-site-label) {
  border: 0;
  background: transparent;
  box-shadow: none;
  color: #fff;
  font-size: var(--text-sm);
  font-weight: 600;
  text-shadow:
    0 0 3px #000,
    0 0 6px #000;
  pointer-events: none;
}

.footprint-map :deep(.fp-site-label::before) {
  display: none;
}

.footprint-map :deep(.fp-site-label > div) {
  display: flex;
  flex-direction: column;
  align-items: center;
  line-height: 1.2;
}

.footprint-map :deep(.fp-site-status) {
  padding: 0 5px;
  border-radius: 999px;
  background: rgb(13 16 21 / 72%);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.footprint-map :deep(.fp-site-status.is-empty) {
  color: var(--status-empty);
}

.footprint-map :deep(.fp-site-status.is-building) {
  color: var(--status-building);
}

.footprint-map :deep(.fp-site-status.is-ready) {
  color: var(--status-ready);
}

.footprint-map :deep(.fp-site-status.is-stale) {
  color: var(--status-stale);
}

.footprint-map :deep(.fp-site-status.is-failed) {
  color: var(--status-failed);
}

.footprint-map :deep(path.fp-site-building) {
  animation: fp-site-building 0.9s linear infinite;
}

@keyframes fp-site-building {
  to {
    stroke-dashoffset: -14;
  }
}

@media (prefers-reduced-motion: reduce) {
  .footprint-map :deep(path.fp-site-building) {
    animation: none;
  }
}

.footprint-map :deep(.fp-site-label.is-muted) {
  opacity: 0.6;
}
</style>
