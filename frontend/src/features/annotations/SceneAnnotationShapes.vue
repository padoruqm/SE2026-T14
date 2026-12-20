<script setup lang="ts">
import { computed } from 'vue'

import { labelAnchor } from '@/features/measure/geometry'
import type { Vec3 } from '@/features/measure'

import { measurementSummary } from './format'
import type { ScenePlacement } from './scene'

interface ScreenPoint {
  x: number
  y: number
  visible: boolean
}

/**
 * Saved measurements (lines and polygons) over the cloud: pink like the pins, with a label of
 * the total length or area. The label selects the annotation; the pin sits on the first vertex.
 */
const props = defineProps<{
  placements: readonly ScenePlacement[]
  project: (point: Vec3) => ScreenPoint
  /** Changes whenever the view moves, so the shapes are placed again. */
  version: number
  selectedId: string | null
}>()
const emit = defineEmits<{ select: [id: string] }>()

const shapes = computed(() => {
  void props.version
  return props.placements.flatMap((placement) => {
    const shape = placement.shape
    if (!shape) return []
    const screen = shape.points.map((point) => props.project(point))
    const edges: { x1: number; y1: number; x2: number; y2: number }[] = []
    const count = shape.closed ? screen.length : screen.length - 1
    for (let i = 0; i < count; i++) {
      const a = screen[i]!
      const b = screen[(i + 1) % screen.length]!
      if (a.visible && b.visible) edges.push({ x1: a.x, y1: a.y, x2: b.x, y2: b.y })
    }
    const fill =
      shape.closed && screen.every((p) => p.visible)
        ? screen.map((p) => `${p.x},${p.y}`).join(' ')
        : ''
    const anchor = props.project(
      shape.closed ? labelAnchor(shape.points) : shape.points[shape.points.length - 1]!,
    )
    return [
      {
        id: placement.annotation.id,
        title: placement.annotation.title,
        closed: shape.closed,
        summary: measurementSummary(placement.annotation),
        edges,
        fill,
        anchor,
      },
    ]
  })
})
</script>

<template>
  <div class="scene-shapes">
    <svg class="shape-svg" aria-hidden="true">
      <g
        v-for="shape in shapes"
        :key="shape.id"
        :class="{ selected: shape.id === selectedId }"
        :data-shape="shape.id"
      >
        <polygon v-if="shape.fill" :points="shape.fill" class="shape-fill" />
        <line
          v-for="(edge, index) in shape.edges"
          :key="index"
          :x1="edge.x1"
          :y1="edge.y1"
          :x2="edge.x2"
          :y2="edge.y2"
          class="shape-edge"
        />
      </g>
    </svg>
    <template v-for="shape in shapes" :key="`l${shape.id}`">
      <button
        v-if="shape.anchor.visible && shape.summary"
        type="button"
        class="shape-label"
        :class="{ selected: shape.id === selectedId, closed: shape.closed }"
        :style="{ left: `${shape.anchor.x}px`, top: `${shape.anchor.y}px` }"
        :aria-label="`Measurement ${shape.title}: ${shape.summary}`"
        :data-shape-label="shape.id"
        @click="emit('select', shape.id)"
      >
        {{ shape.summary }}
      </button>
    </template>
  </div>
</template>

<style scoped>
.scene-shapes {
  position: absolute;
  inset: 0;
  z-index: 1;
  overflow: hidden;
  pointer-events: none;
}

.shape-svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}

.shape-edge {
  stroke: #ffc400;
  stroke-width: 2.5;
  stroke-linecap: round;
  filter: drop-shadow(0 0 1.5px rgb(0 0 0 / 95%));
}

.selected .shape-edge {
  stroke-width: 4;
}

.shape-fill {
  fill: rgb(255 196 0 / 14%);
}

.shape-label {
  position: absolute;
  min-height: 0;
  padding: 1px 6px;
  border: 1px solid #ffc400;
  border-radius: 4px;
  background: rgb(10 12 16 / 82%);
  color: #fff;
  font: 600 12px/1.3 var(--font-sans, sans-serif);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  pointer-events: auto;
  transform: translate(10px, -50%);
}

.shape-label.closed {
  transform: translate(-50%, -50%);
}

.shape-label.selected {
  border-width: 2px;
  box-shadow: 0 0 0 2px rgb(255 255 255 / 50%);
}
</style>
