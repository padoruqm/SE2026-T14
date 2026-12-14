<script lang="ts">
import L from '@/features/map/leaflet'

import { MEASURE_COLOR, isMeasurement } from './api'

// A pink pin: no other map feature uses this colour (tiles grey, survey amber, sites blue,
// CRS badges orange), and the white rim keeps it readable on OpenStreetMap and on imagery.
export const MARKER_COLOR = '#ff3d9a'
const PIN = `<svg viewBox="0 0 28 36" width="28" height="36" aria-hidden="true"><path d="M14 34.5S3 24.3 3 14.5a11 11 0 0 1 22 0c0 9.8-11 20-11 20Z" fill="${MARKER_COLOR}" stroke="#fff" stroke-width="2"/><circle cx="14" cy="14.5" r="4.2" fill="#fff"/></svg>`

// Measurements: a yellow diamond with a dark rim, so they never read as annotation pins.
const MEASURE_PIN = `<svg viewBox="0 0 28 36" width="28" height="36" aria-hidden="true"><path d="M14 20 6 12l8-8 8 8Z" fill="${MEASURE_COLOR}" stroke="#1a1a1a" stroke-width="2"/><path d="M14 20v14" stroke="#1a1a1a" stroke-width="2.5"/><path d="M14 20v14" stroke="${MEASURE_COLOR}" stroke-width="1.2"/></svg>`

export function markerIcon(state: 'normal' | 'selected' | 'pending', measure = false): L.DivIcon {
  return L.divIcon({
    className: `ann-marker is-${state}${measure ? ' is-measure' : ''}`,
    html: measure ? MEASURE_PIN : PIN,
    iconSize: [28, 36],
    iconAnchor: [14, 35],
    // The name sits centred just below the tip.
    tooltipAnchor: [0, 0],
    popupAnchor: [0, -34],
  })
}
</script>

<script setup lang="ts">
import { onBeforeUnmount, watch } from 'vue'

import type { Annotation } from './api'
import { kindLabel, measurementSummary } from './format'

const props = withDefaults(
  defineProps<{
    map: L.Map | null
    annotations: readonly Annotation[]
    selectedId?: string | null
    /** A position waiting for its form, drawn as a faded pin. */
    pending?: { lon: number; lat: number } | null
  }>(),
  { selectedId: null, pending: null },
)
const emit = defineEmits<{ select: [id: string] }>()

let group: L.FeatureGroup | null = null
let pendingMarker: L.Marker | null = null
const markers = new Map<string, L.Marker>()
const shapes = new Map<string, L.Path>()
/** Below this zoom a measurement is a few pixels long: its value label would only hide others. */
const LABEL_MIN_ZOOM = 15

// Values under the names only once zoomed in: further out they would hide each other.
function applyLabelZoom(): void {
  const zoom = props.map?.getZoom() ?? 0
  props.map?.getContainer().classList.toggle('ann-values-hidden', zoom < LABEL_MIN_ZOOM)
}

/** A measured line or polygon: an amber stroke on a dark casing (reads on OSM and imagery). */
function addShape(annotation: Annotation): void {
  const lonlat = annotation.lonlat
  if (!group || annotation.kind === 'point' || !lonlat || lonlat.length < 2) return
  const latlngs = lonlat.map(([lon, lat]) => L.latLng(lat, lon))
  const closed = annotation.kind === 'polygon'
  const selected = annotation.id === props.selectedId
  const make = (options: L.PolylineOptions): L.Polyline =>
    closed ? (L.polygon(latlngs, options) as unknown as L.Polyline) : L.polyline(latlngs, options)
  group.addLayer(
    make({
      color: '#1a1a1a',
      weight: selected ? 8 : 6,
      opacity: 0.7,
      fill: false,
      interactive: false,
    }),
  )
  const shape = make({
    color: MEASURE_COLOR,
    weight: selected ? 5 : 3,
    fillColor: MEASURE_COLOR,
    fillOpacity: closed ? 0.18 : 0,
    className: `ann-shape ann-shape-${annotation.kind}`,
  })
  // The name (and the measured value) at the start of a line, in the middle of an area.
  const summary = measurementSummary(annotation)
  const name = document.createElement('span')
  name.className = 'ann-name-title'
  name.textContent = annotation.title
  const content = document.createElement('div')
  content.append(name)
  if (summary) {
    const value = document.createElement('span')
    value.className = 'ann-name-value'
    value.textContent = `${kindLabel(annotation.kind)} ${summary}`
    content.append(value)
  }
  const at = closed ? L.latLngBounds(latlngs).getCenter() : latlngs[0]!
  const tag = L.tooltip({
    permanent: true,
    direction: closed ? 'center' : 'bottom',
    offset: closed ? [0, 0] : [0, 6],
    className: 'ann-name is-measure',
    interactive: true,
  })
    .setLatLng(at)
    .setContent(content)
  tag.on('click', () => emit('select', annotation.id))
  group.addLayer(tag)
  shape.on('click', () => emit('select', annotation.id))
  group.addLayer(shape)
  shapes.set(annotation.id, shape)
  shape.getElement()?.setAttribute('aria-label', `Measurement ${annotation.title}`)
}

function style(id: string): void {
  shapes.get(id)?.setStyle({ weight: id === props.selectedId ? 5 : 3 })
  const marker = markers.get(id)
  if (!marker) return
  const selected = id === props.selectedId
  const annotation = props.annotations.find((item) => item.id === id)
  marker.setIcon(
    markerIcon(selected ? 'selected' : 'normal', annotation ? isMeasurement(annotation) : false),
  )
  marker.setZIndexOffset(selected ? 1000 : 0)
  label(marker, id)
}

function label(marker: L.Marker, id: string): void {
  const element = marker.getElement()
  const annotation = props.annotations.find((entry) => entry.id === id)
  if (!element || !annotation) return
  element.setAttribute('aria-label', `Annotation ${annotation.title}`)
  element.dataset.annotation = id
}

// Reloads of the same annotations leave the markers alone, so they do not blink.
let builtFrom = ''

function build(): void {
  if (!group) return
  const key = JSON.stringify(props.annotations)
  if (key === builtFrom) return
  builtFrom = key
  group.clearLayers()
  markers.clear()
  shapes.clear()
  for (const annotation of props.annotations) addShape(annotation)
  for (const annotation of props.annotations) {
    // Lines and areas are drawn and named by addShape; only points get a marker.
    if ((annotation.kind ?? 'point') !== 'point' && (annotation.lonlat?.length ?? 0) >= 2) continue
    const { id } = annotation
    const marker = L.marker([annotation.lat, annotation.lon], {
      icon: markerIcon(id === props.selectedId ? 'selected' : 'normal', isMeasurement(annotation)),
      zIndexOffset: id === props.selectedId ? 1000 : 0,
      riseOnHover: true,
    })
    marker.bindTooltip(annotation.title, {
      direction: 'bottom',
      permanent: true,
      className: `ann-name${isMeasurement(annotation) ? ' is-measure' : ''}`,
      offset: [0, 2],
    })
    // Leaflet also fires click for Enter on a focused marker.
    marker.on('click', () => emit('select', id))
    group.addLayer(marker)
    markers.set(id, marker)
    label(marker, id)
  }
  applyLabelZoom()
}

function applyPending(): void {
  pendingMarker?.remove()
  pendingMarker = null
  if (!props.map || !props.pending) return
  pendingMarker = L.marker([props.pending.lat, props.pending.lon], {
    icon: markerIcon('pending'),
    interactive: false,
    keyboard: false,
  }).addTo(props.map)
}

watch(
  () => props.map,
  (map, previous) => {
    previous?.off('zoomend', applyLabelZoom)
    map?.on('zoomend', applyLabelZoom)
    group?.remove()
    group = map ? L.featureGroup().addTo(map) : null
    builtFrom = ''
    build()
    applyPending()
  },
  { immediate: true },
)
watch(() => props.annotations, build)
watch(
  () => props.selectedId,
  (id, previous) => {
    if (previous) style(previous)
    if (id) style(id)
  },
)
watch(() => props.pending, applyPending)

onBeforeUnmount(() => {
  props.map?.off('zoomend', applyLabelZoom)
  group?.remove()
  pendingMarker?.remove()
  markers.clear()
  shapes.clear()
})

/** The bounds of every marker, or null when there are none. */
function bounds(): L.LatLngBounds | null {
  const result = group?.getBounds()
  return result?.isValid() ? result : null
}

defineExpose({ bounds })
</script>

<template>
  <span hidden />
</template>

<style>
/* Leaflet builds these elements outside the component, so the styles are global (ann- prefix). */
.ann-marker {
  background: none;
  border: 0;
}

.ann-marker svg {
  display: block;
  filter: drop-shadow(0 1px 2px rgb(0 0 0 / 70%));
  transform-origin: 50% 100%;
  transition: transform 0.12s;
}

.ann-marker:hover svg,
.ann-marker:focus-visible svg {
  transform: scale(1.12);
}

.ann-marker:focus-visible {
  box-shadow: none;
}

.ann-marker.is-selected svg {
  filter: drop-shadow(0 0 3px #fff) drop-shadow(0 1px 3px rgb(0 0 0 / 80%));
  transform: scale(1.3);
}

.ann-marker.is-pending svg {
  opacity: 0.6;
  animation: ann-bob 1s ease-in-out infinite alternate;
}

@keyframes ann-bob {
  to {
    transform: translateY(-4px);
  }
}

.leaflet-tooltip.ann-tooltip {
  padding: 2px var(--space-2);
  border: 1px solid #ff3d9a;
  border-radius: var(--radius-sm);
  background: var(--color-surface);
  box-shadow: 0 4px 12px rgb(0 0 0 / 40%);
  color: var(--color-text);
  font-size: var(--text-sm);
  font-weight: 600;
}

.leaflet-tooltip.ann-name {
  padding: 0 5px;
  border: 0;
  border-radius: 3px;
  background: rgb(10 12 16 / 78%);
  box-shadow: none;
  color: #fff;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.45;
  text-align: center;
  white-space: nowrap;
  cursor: pointer;
}

.leaflet-tooltip.ann-name::before {
  display: none;
}

.leaflet-tooltip.ann-name.is-measure {
  box-shadow: inset 0 -2px 0 #ffc400;
}

.ann-name-title,
.ann-name-value {
  display: block;
}

.ann-name-value {
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  opacity: 0.85;
}

.ann-values-hidden .ann-name-value {
  display: none;
}

.leaflet-tooltip.ann-measure-label {
  padding: 1px 6px;
  border: 1px solid #ff3d9a;
  border-radius: 4px;
  background: rgb(10 12 16 / 82%);
  box-shadow: none;
  color: #fff;
  font-size: var(--text-xs);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  cursor: pointer;
}

.leaflet-tooltip.ann-measure-label::before {
  display: none;
}

.leaflet-tooltip-top.ann-tooltip::before {
  border-top-color: #ff3d9a;
}

@media (prefers-reduced-motion: reduce) {
  .ann-marker.is-pending svg {
    animation: none;
  }
}
</style>
