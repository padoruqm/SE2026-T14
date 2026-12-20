<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import type { PickEvent } from '@/features/viewer/pickingService'
import type { PotreeViewerHandle } from '@/features/viewer/potreeViewer'

import { labelAnchor } from './geometry'
import type { Vec3 } from './measurement'
import { distanceUnit, formatArea, formatDistance } from './units'
import type { MeasureTool } from './useMeasureTool'

/**
 * The Measure tool in the 3D view: owns the clicks through the viewer's picking service while
 * it is on, takes the keys (Enter, Backspace, Esc), and draws the measurement over the cloud
 * with labels that read on dark and light backgrounds.
 */
const props = defineProps<{
  tool: MeasureTool
  handle: PotreeViewerHandle | null
  crs: string | null
}>()

/** A click this close (pixels) to the first vertex of an area closes it. */
const CLOSE_RADIUS_PX = 12

const { active, mode, vertices, finished } = props.tool
const version = ref(0)
const cursor = ref<{ x: number; y: number } | null>(null)
const miss = ref(false)
let missTimer: ReturnType<typeof setTimeout> | undefined

function project(point: Vec3) {
  return props.handle?.project(point) ?? { x: NaN, y: NaN, visible: false }
}

// Placed again after each frame, only while there is something to place.
let stopUpdates: (() => void) | null = null
watch(
  () => [props.handle, active.value && vertices.value.length > 0] as const,
  ([handle, needed]) => {
    stopUpdates?.()
    stopUpdates = handle && needed ? handle.onUpdate(() => (version.value += 1)) : null
  },
  { immediate: true },
)

function showMiss(): void {
  miss.value = true
  clearTimeout(missTimer)
  missTimer = setTimeout(() => (miss.value = false), 1800)
}

function onClick(event: PickEvent): void {
  const first = vertices.value[0]
  if (mode.value === 'area' && first && props.tool.canFinish.value) {
    const screen = project(first)
    if (
      screen.visible &&
      Math.hypot(screen.x - event.mouse.x, screen.y - event.mouse.y) <= CLOSE_RADIUS_PX
    ) {
      props.tool.finish()
      return
    }
  }
  const hit = event.pick()
  if (!hit) {
    showMiss()
    return
  }
  miss.value = false
  props.tool.add(hit)
}

function onDoubleClick(event: PickEvent): void {
  // The first click of the pair already placed the vertex.
  if (!props.tool.finish()) onClick(event)
}

let release: (() => void) | null = null
watch(
  () => [active.value, props.handle] as const,
  ([on, handle]) => {
    release?.()
    release = null
    if (!on || !handle) return
    release = handle.picking.claim('measure', {
      onClick,
      onDoubleClick,
      // Another tool, a tab or the viewer took the clicks: the measure tool goes away.
      onRelease: () => {
        release = null
        props.tool.stop()
      },
    })
  },
  { immediate: true },
)

// Rubber band to the cursor: screen space only, no picking while the mouse moves.
let moveTarget: HTMLElement | null = null
const onMove = (event: PointerEvent) => {
  const bounds = moveTarget!.getBoundingClientRect()
  cursor.value = { x: event.clientX - bounds.left, y: event.clientY - bounds.top }
}
const onLeave = () => (cursor.value = null)
watch(
  () => (active.value ? (props.handle?.raw.renderer.domElement ?? null) : null),
  (canvas) => {
    moveTarget?.removeEventListener('pointermove', onMove)
    moveTarget?.removeEventListener('pointerleave', onLeave)
    moveTarget = canvas
    cursor.value = null
    canvas?.addEventListener('pointermove', onMove)
    canvas?.addEventListener('pointerleave', onLeave)
  },
  { immediate: true },
)

function typingIn(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  if (target.closest('[role="dialog"]')) return true
  if (target.isContentEditable) return true
  if (target instanceof HTMLInputElement)
    return !['checkbox', 'radio', 'button', 'range'].includes(target.type)
  return target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement
}

function onKeydown(event: KeyboardEvent): void {
  if (!active.value || event.altKey || event.ctrlKey || event.metaKey || typingIn(event.target)) {
    return
  }
  if (event.key === 'Escape') props.tool.escape()
  else if (event.key === 'Backspace') props.tool.undo()
  else if (event.key === 'Enter') {
    if (!props.tool.finish()) return
  } else return
  event.preventDefault()
}
onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  clearTimeout(missTimer)
  stopUpdates?.()
  release?.()
  moveTarget?.removeEventListener('pointermove', onMove)
  moveTarget?.removeEventListener('pointerleave', onLeave)
})

const geographic = computed(() => distanceUnit(props.crs).geographic)
const screen = computed(() => {
  void version.value
  return vertices.value.map((vertex) => project(vertex))
})

interface Edge {
  x1: number
  y1: number
  x2: number
  y2: number
  closing: boolean
}

const edges = computed<Edge[]>(() => {
  const points = screen.value
  const closed = mode.value === 'area' && points.length >= 3
  const result: Edge[] = []
  for (let i = 0; i + 1 < points.length || (closed && i < points.length); i++) {
    const a = points[i]!
    const b = points[(i + 1) % points.length]!
    if (!a.visible || !b.visible) continue
    result.push({ x1: a.x, y1: a.y, x2: b.x, y2: b.y, closing: i === points.length - 1 })
  }
  return result
})

const fill = computed(() =>
  mode.value === 'area' && screen.value.length >= 3 && screen.value.every((p) => p.visible)
    ? screen.value.map((p) => `${p.x},${p.y}`).join(' ')
    : '',
)

const rubber = computed(() => {
  const at = cursor.value
  if (!at || finished.value || mode.value === 'point') return []
  const points = screen.value
  const last = points[points.length - 1]
  const lines = last?.visible ? [{ x1: last.x, y1: last.y, x2: at.x, y2: at.y }] : []
  const first = points[0]
  if (mode.value === 'area' && points.length >= 2 && first?.visible) {
    lines.push({ x1: at.x, y1: at.y, x2: first.x, y2: first.y })
  }
  return lines
})

interface Label {
  key: string
  x: number
  y: number
  lines: string[]
  kind: 'segment' | 'total' | 'point' | 'area'
}

const labels = computed<Label[]>(() => {
  const points = screen.value
  const result: Label[] = []
  if (geographic.value) return result
  const crs = props.crs
  if (mode.value === 'point') {
    const p = vertices.value[0]
    const s = points[0]
    if (p && s?.visible) {
      result.push({
        key: 'point',
        x: s.x,
        y: s.y,
        kind: 'point',
        lines: [
          `E ${p.x.toFixed(2)}  N ${p.y.toFixed(2)}`,
          `Z ${p.z.toFixed(2)} ${distanceUnit(crs).label}`,
        ],
      })
    }
    return result
  }
  const segments =
    mode.value === 'distance'
      ? (props.tool.polyline.value?.segments ?? [])
      : (props.tool.polygon.value?.segments ?? [])
  segments.forEach((segment, index) => {
    const a = project(segment.from)
    const b = project(segment.to)
    if (!a.visible || !b.visible) return
    // Short legs on screen would only overlap their neighbours.
    if (Math.hypot(a.x - b.x, a.y - b.y) < 60) return
    result.push({
      key: `s${index}`,
      x: (a.x + b.x) / 2,
      y: (a.y + b.y) / 2,
      kind: 'segment',
      lines: [formatDistance(segment.length3d, crs)],
    })
  })
  const line = props.tool.polyline.value
  const last = points[points.length - 1]
  if (line && last?.visible && line.segments.length > 1) {
    result.push({
      key: 'total',
      x: last.x,
      y: last.y,
      kind: 'total',
      lines: [
        `Σ ${formatDistance(line.length3d, crs)}`,
        `horiz. ${formatDistance(line.length2d, crs)}`,
      ],
    })
  }
  const ring = props.tool.polygon.value
  if (ring) {
    const anchor = project(labelAnchor(vertices.value))
    if (anchor.visible) {
      result.push({
        key: 'area',
        x: anchor.x,
        y: anchor.y,
        kind: 'area',
        lines: [formatArea(ring.area, crs), `perim. ${formatDistance(ring.perimeter, crs)}`],
      })
    }
  }
  return withoutOverlaps(result)
})

/** Rough screen box of a label (12-13 px font, about 7 px per character). */
function box(label: Label) {
  const width = Math.max(...label.lines.map((line) => line.length)) * 7 + 14
  const height = label.lines.length * 17 + 4
  if (label.kind === 'segment' || label.kind === 'area') {
    return { left: label.x - width / 2, top: label.y - height / 2, width, height }
  }
  return { left: label.x + 10, top: label.y - height * 1.1, width, height }
}

/** Segment labels give way to the totals and to each other, so nothing is unreadable. */
function withoutOverlaps(labels: Label[]): Label[] {
  const kept: Label[] = labels.filter((label) => label.kind !== 'segment')
  const boxes = kept.map(box)
  const overlaps = (a: ReturnType<typeof box>, b: ReturnType<typeof box>) =>
    a.left < b.left + b.width &&
    b.left < a.left + a.width &&
    a.top < b.top + b.height &&
    b.top < a.top + a.height
  for (const label of labels) {
    if (label.kind !== 'segment') continue
    const own = box(label)
    if (boxes.some((other) => overlaps(own, other))) continue
    kept.push(label)
    boxes.push(own)
  }
  return labels.filter((label) => kept.includes(label))
}

const hint = computed(() => {
  if (miss.value) return 'No point under the cursor. Click on the cloud.'
  if (mode.value === 'point') return 'Click a point of the cloud to read it. Esc stops.'
  const count = vertices.value.length
  if (finished.value) return 'Done. Click to start a new measurement. Esc clears.'
  if (mode.value === 'distance') {
    return count < 2
      ? 'Click points along the line. Esc stops.'
      : 'Enter or double-click finishes · Backspace removes the last point · Esc clears'
  }
  return count < 3
    ? 'Click the corners of the area. Esc stops.'
    : 'Click the first point, Enter or double-click closes · Backspace undo · Esc clears'
})
</script>

<template>
  <div v-if="active" class="measure-scene" data-testid="measure-scene">
    <svg class="measure-svg" aria-hidden="true">
      <polygon v-if="fill" :points="fill" class="m-fill" :class="{ draft: !finished }" />
      <line
        v-for="(edge, index) in edges"
        :key="`e${index}`"
        :x1="edge.x1"
        :y1="edge.y1"
        :x2="edge.x2"
        :y2="edge.y2"
        class="m-edge"
        :class="{ closing: edge.closing && mode === 'area' && !finished }"
      />
      <line
        v-for="(line, index) in rubber"
        :key="`r${index}`"
        :x1="line.x1"
        :y1="line.y1"
        :x2="line.x2"
        :y2="line.y2"
        class="m-rubber"
      />
      <template v-for="(point, index) in screen" :key="`v${index}`">
        <circle
          v-if="point.visible"
          :cx="point.x"
          :cy="point.y"
          :r="index === 0 && mode === 'area' && !finished ? 7 : 5"
          class="m-vertex"
          :class="{ first: index === 0 && mode === 'area' }"
        />
      </template>
    </svg>
    <span
      v-for="label in labels"
      :key="label.key"
      class="m-label"
      :class="`is-${label.kind}`"
      :style="{ left: `${label.x}px`, top: `${label.y}px` }"
    >
      <span v-for="(line, index) in label.lines" :key="index">{{ line }}</span>
    </span>
    <p class="measure-chip" :class="{ miss }" role="status" data-testid="measure-hint">
      {{ hint }}
    </p>
  </div>
</template>

<style scoped>
.measure-scene {
  position: absolute;
  inset: 0;
  z-index: 2;
  overflow: hidden;
  pointer-events: none;
}

.measure-svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}

/* Yellow with a dark casing: readable over a black, white or coloured background. */
.m-edge,
.m-rubber {
  stroke: #ffd400;
  stroke-width: 2.5;
  stroke-linecap: round;
  filter: drop-shadow(0 0 1.5px rgb(0 0 0 / 95%));
}

.m-edge.closing,
.m-rubber {
  stroke-dasharray: 6 5;
  stroke-width: 2;
}

.m-rubber {
  opacity: 0.8;
}

.m-fill {
  fill: rgb(255 212 0 / 18%);
  stroke: none;
}

.m-fill.draft {
  fill: rgb(255 212 0 / 10%);
}

.m-vertex {
  fill: #ffd400;
  stroke: #111;
  stroke-width: 1.5;
}

.m-vertex.first {
  fill: #fff;
  stroke: #ffd400;
  stroke-width: 2.5;
}

.m-label {
  position: absolute;
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 1px 6px;
  border: 1px solid rgb(255 212 0 / 85%);
  border-radius: 4px;
  background: rgb(10 12 16 / 82%);
  color: #fff;
  font: 600 12px/1.3 var(--font-sans, sans-serif);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  transform: translate(-50%, -50%);
}

.m-label.is-area {
  border-width: 2px;
  font-size: 13px;
}

.m-label.is-total {
  border-width: 2px;
  font-size: 13px;
  transform: translate(10px, -110%);
}

.m-label.is-point {
  align-items: flex-start;
  transform: translate(10px, -110%);
}

.measure-chip {
  position: absolute;
  top: var(--space-3);
  left: 50%;
  max-width: calc(100% - 2 * var(--space-3));
  padding: var(--space-2) var(--space-3);
  border: 1px solid #ffd400;
  border-radius: 999px;
  background: var(--color-overlay);
  box-shadow: 0 4px 16px rgb(0 0 0 / 40%);
  color: var(--color-text);
  font-size: var(--text-sm);
  text-align: center;
  transform: translateX(-50%);
  backdrop-filter: blur(6px);
}

.measure-chip.miss {
  border-color: var(--color-warning);
  color: var(--color-warning);
}
</style>
