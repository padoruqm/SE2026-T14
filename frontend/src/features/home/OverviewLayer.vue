<script setup lang="ts">
import { onBeforeUnmount, watch } from 'vue'

import type { ExportRecord } from '@/features/exports/api'
import L from '@/features/map/leaflet'
import { EXTENT_COLOR } from '@/features/map/overlays/shapes'
import { siteLabel, siteStyle } from '@/features/map/siteStyle'

import { haloStyle, ringToLatLngs, tileCode } from './mapStyle'
import type { WorkspaceProject } from './useWorkspace'

/**
 * Projects that are not open, drawn as their own map draws them (tiles in the project's colour,
 * sites by status with their labels), plus export extents. Clicks go through to the map, which
 * lists everything there. Annotations are drawn by the page with the shared pins.
 */
const props = defineProps<{
  map: L.Map | null
  projects: WorkspaceProject[]
  exports: ExportRecord[]
  show: { tiles: boolean; sites: boolean; exports: boolean }
  selectedExportId: string | null
}>()

const LABEL_ZOOM = 13
const groups = {
  tiles: L.featureGroup(),
  labels: L.featureGroup(),
  sites: L.featureGroup(),
  exports: L.featureGroup(),
}

// Reloads of the same data leave the layers alone, so the labels do not blink.
let drawnFrom = ''

function draw(): void {
  const key = JSON.stringify([
    props.projects.map(({ project, color, features }) => [
      project.id,
      project.name,
      color,
      features,
    ]),
    props.exports.map((record) => [record.id, record.filename, record.polygon]),
    props.selectedExportId,
  ])
  if (key === drawnFrom) return sync()
  drawnFrom = key
  for (const group of Object.values(groups)) group.clearLayers()
  for (const { project, color, features } of props.projects) {
    for (const feature of features) {
      const p = feature.properties
      const ring = ringToLatLngs(feature.geometry.coordinates[0] ?? [])
      if (p.kind === 'tile') {
        if (p.inDefaultLayer === false) continue
        L.polygon(ring, haloStyle(2)).addTo(groups.tiles)
        L.polygon(ring, { color, weight: 2, opacity: 1, fillColor: color, fillOpacity: 0.05 })
          .bindTooltip(`${project.name} · ${p.name}`, { sticky: true })
          .addTo(groups.tiles)
        L.tooltip({
          permanent: true,
          direction: 'center',
          className: 'lz-tile-label',
          interactive: false,
        })
          .setLatLng(L.latLngBounds(ring).getCenter())
          .setContent(tileCode(p.name))
          .addTo(groups.labels)
      } else if (p.kind === 'site') {
        L.polygon(ring, siteStyle(p, false))
          .bindTooltip(siteLabel(p, null), {
            permanent: true,
            direction: 'center',
            className: 'fp-site-label',
          })
          .addTo(groups.sites)
      }
    }
  }
  for (const record of props.exports) {
    if (!record.polygon?.length) continue
    const selected = record.id === props.selectedExportId
    L.polygon(ringToLatLngs(record.polygon), {
      color: EXTENT_COLOR,
      weight: selected ? 3.5 : 2,
      dashArray: selected ? undefined : '2 6',
      fill: selected,
      fillOpacity: 0.12,
    })
      .bindTooltip(record.filename, { sticky: true })
      .addTo(groups.exports)
  }
  sync()
}

function sync(): void {
  const m = props.map
  if (!m) return
  const want = {
    tiles: props.show.tiles,
    labels: props.show.tiles && m.getZoom() >= LABEL_ZOOM,
    sites: props.show.sites,
    exports: props.show.exports,
  }
  for (const [key, group] of Object.entries(groups) as [keyof typeof groups, L.FeatureGroup][]) {
    if (want[key] && !m.hasLayer(group)) group.addTo(m)
    if (!want[key] && m.hasLayer(group)) group.remove()
  }
  groups.exports.bringToFront()
  groups.sites.bringToFront()
}

watch(
  () => props.map,
  (m, old) => {
    old?.off('zoomend', sync)
    m?.on('zoomend', sync)
    drawnFrom = ''
    draw()
  },
  { immediate: true },
)
watch(() => [props.projects, props.exports, props.selectedExportId], draw)
watch(() => ({ ...props.show }), sync)

onBeforeUnmount(() => {
  props.map?.off('zoomend', sync)
  for (const group of Object.values(groups)) group.remove()
})
</script>

<template>
  <span hidden />
</template>
