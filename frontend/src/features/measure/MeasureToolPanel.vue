<script setup lang="ts">
import { computed } from 'vue'

import { CLASSIFICATION_LEGEND } from '@/features/viewer/classificationLegend'

import {
  distanceUnit,
  formatArea,
  formatCoordinate,
  formatDistance,
  formatSignedDistance,
  formatSlope,
  signed,
} from './units'
import type { MeasureMode, MeasureTool } from './useMeasureTool'

const props = withDefaults(
  defineProps<{
    tool: MeasureTool
    crs: string | null
    /** Viewers (and editors without the lock) measure but cannot save. */
    readonly: boolean
    /** False until the cloud is on screen. */
    ready?: boolean
  }>(),
  { ready: true },
)

const { active, mode, vertices, finished, point, polyline, polygon, canFinish } = props.tool

const MODES: { id: MeasureMode; label: string; hint: string }[] = [
  { id: 'point', label: 'Point', hint: 'Coordinates and attributes of one point' },
  { id: 'distance', label: 'Distance', hint: 'A polyline: segment and total lengths, slopes' },
  { id: 'area', label: 'Area', hint: 'A closed polygon: horizontal area and perimeter' },
]

const unit = computed(() => distanceUnit(props.crs))
const length = (value: number) => formatDistance(value, props.crs)
const coordinate = (value: number) => formatCoordinate(value, props.crs)

function className(code: number | undefined): string {
  if (code === undefined) return ''
  const label = CLASSIFICATION_LEGEND.find((entry) => entry.code === code)?.label
  return label ? `${code} · ${label}` : String(code)
}

function toggle(): void {
  if (active.value) props.tool.stop()
  else props.tool.start()
}

function chooseMode(next: MeasureMode): void {
  props.tool.setMode(next)
  if (!active.value) props.tool.start()
}

const instruction = computed(() => {
  if (!active.value) return null
  if (mode.value === 'point') return 'Click a point of the cloud.'
  if (finished.value) return 'Finished. The next click starts a new measurement.'
  if (mode.value === 'distance') {
    return vertices.value.length < 2
      ? 'Click points along the line in the 3D view.'
      : 'Keep clicking to add points. Enter or a double click finishes.'
  }
  return vertices.value.length < 3
    ? 'Click the corners of the area in the 3D view.'
    : 'Click the first point, press Enter or double-click to close the area.'
})
</script>

<template>
  <section class="measure-tool" aria-labelledby="measure-tool-heading">
    <h2 id="measure-tool-heading">Measure</h2>

    <div class="modes" role="radiogroup" aria-label="What to measure">
      <button
        v-for="item in MODES"
        :key="item.id"
        type="button"
        role="radio"
        class="mode"
        :aria-checked="mode === item.id"
        :title="item.hint"
        @click="chooseMode(item.id)"
      >
        {{ item.label }}
      </button>
    </div>

    <button
      type="button"
      :class="{ primary: !active }"
      :aria-pressed="active"
      :disabled="!ready && !active"
      data-testid="measure-toggle"
      @click="toggle"
    >
      {{ active ? 'Stop measuring' : 'Start measuring' }}
    </button>

    <p v-if="!active" class="muted small">
      Picks snap to the point under the cursor (7 px at most) and measure in the site CRS ({{
        crs ?? 'unknown'
      }}). Measurements stay while this tab is open; save one to keep it.
    </p>
    <p v-else class="instruction small" role="status">{{ instruction }}</p>

    <p v-if="active && unit.geographic && mode !== 'point'" class="warning small">
      This cloud uses angular coordinates (degrees): lengths and areas would be meaningless.
    </p>

    <dl v-if="point" class="results" data-testid="measure-point">
      <dt>E (X)</dt>
      <dd>{{ coordinate(point.x) }}</dd>
      <dt>N (Y)</dt>
      <dd>{{ coordinate(point.y) }}</dd>
      <dt>Z</dt>
      <dd>{{ coordinate(point.z) }}</dd>
      <template v-if="point.attributes?.classification !== undefined">
        <dt>Class</dt>
        <dd>{{ className(point.attributes.classification) }}</dd>
      </template>
      <template v-if="point.attributes?.intensity !== undefined">
        <dt>Intensity</dt>
        <dd>{{ point.attributes.intensity }}</dd>
      </template>
      <template v-if="point.attributes?.returnNumber !== undefined">
        <dt>Return</dt>
        <dd>
          {{ point.attributes.returnNumber
          }}<template v-if="point.attributes.numberOfReturns !== undefined">
            of {{ point.attributes.numberOfReturns }}</template
          >
        </dd>
      </template>
    </dl>

    <template v-else-if="polyline && !unit.geographic">
      <dl class="results totals" data-testid="measure-distance">
        <dt>Length (3D)</dt>
        <dd>{{ length(polyline.length3d) }}</dd>
        <dt>Horizontal</dt>
        <dd>{{ length(polyline.length2d) }}</dd>
        <dt>Height diff.</dt>
        <dd>{{ formatSignedDistance(polyline.heightDiff, crs) }}</dd>
      </dl>
      <table class="segments" data-testid="measure-segments">
        <caption class="sr-only">
          Segments
        </caption>
        <thead>
          <tr>
            <th scope="col">#</th>
            <th scope="col">Horiz.</th>
            <th scope="col">3D</th>
            <th scope="col">Δz</th>
            <th scope="col">Slope</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(segment, index) in polyline.segments" :key="index">
            <td>{{ index + 1 }}</td>
            <td>{{ segment.length2d.toFixed(2) }}</td>
            <td>{{ segment.length3d.toFixed(2) }}</td>
            <td>{{ signed(segment.dz, 2) }}</td>
            <td>{{ formatSlope(segment.slopeDeg, segment.slopePercent) }}</td>
          </tr>
        </tbody>
      </table>
      <p class="muted small">Lengths in {{ unit.label }}.</p>
    </template>

    <template v-else-if="polygon && !unit.geographic">
      <dl class="results totals" data-testid="measure-area">
        <dt>Area (horiz.)</dt>
        <dd>{{ formatArea(polygon.area, crs) }}</dd>
        <dt>Perimeter</dt>
        <dd>{{ length(polygon.perimeter) }}</dd>
        <dt>Perimeter 3D</dt>
        <dd>{{ length(polygon.perimeter3d) }}</dd>
        <dt>Corners</dt>
        <dd>{{ vertices.length }}</dd>
      </dl>
      <p v-if="polygon.selfIntersecting" class="warning small" role="alert">
        The outline crosses itself, so its area is wrong. Undo the last points.
      </p>
    </template>

    <div v-if="active && vertices.length > 0" class="row">
      <button v-if="mode !== 'point'" type="button" :disabled="!canFinish" @click="tool.finish()">
        Finish <kbd>Enter</kbd>
      </button>
      <button v-if="mode !== 'point'" type="button" @click="tool.undo()">
        Undo point <kbd>⌫</kbd>
      </button>
      <button type="button" @click="tool.clear()">Clear <kbd>Esc</kbd></button>
    </div>
  </section>
</template>

<style scoped>
.measure-tool {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: var(--space-3);
}

.measure-tool h2 {
  margin-bottom: 0;
}

.modes {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius);
  overflow: hidden;
}

.mode {
  border: 0;
  border-radius: 0;
  background: transparent;
}

.mode + .mode {
  border-left: 1px solid var(--color-border-strong);
}

.mode[aria-checked='true'] {
  background: rgb(255 212 0 / 16%);
  color: #ffd400;
  font-weight: 600;
}

.small {
  font-size: var(--text-sm);
}

.instruction {
  padding: var(--space-2) var(--space-3);
  border-left: 3px solid #ffd400;
  background: var(--color-bg);
}

.warning {
  color: var(--color-warning);
}

.success {
  color: var(--color-success);
}

.results {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: 0;
  padding: var(--space-3);
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
  background: var(--color-bg);
  font-variant-numeric: tabular-nums;
}

.results dt {
  color: var(--color-text-muted);
}

.results dd {
  overflow-wrap: anywhere;
  text-align: right;
}

.totals dd {
  font-weight: 600;
}

.segments {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
}

.segments th,
.segments td {
  padding: 2px 4px;
  border-bottom: 1px solid var(--color-border);
  text-align: right;
}

.segments th {
  color: var(--color-text-muted);
  font-weight: 600;
}

.row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.quick {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
}

.quick h3 {
  font-size: var(--text-sm);
}

.quick .check {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-sm);
}

.quick .field {
  display: grid;
  grid-template-columns: auto 1fr;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-sm);
}

kbd {
  padding: 0 4px;
  border: 1px solid var(--color-border-strong);
  border-radius: 3px;
  color: var(--color-text-muted);
  font-size: var(--text-xs);
}
</style>
