<script setup lang="ts">
import { computed } from 'vue'

import type { PolygonMode } from './recipe'
import type { PolygonDraft } from './polygonDraft'

interface ScreenPoint {
  x: number
  y: number
  visible: boolean
}

const props = defineProps<{
  draft: PolygonDraft
  /** Colours the fill: removing what is inside is drawn red, keeping it cyan. */
  mode: PolygonMode
  project: (vertex: { x: number; y: number; z: number }) => ScreenPoint
  /** Changes whenever the view moves, so the outline is placed again. */
  version: number
}>()

const screen = computed(() => {
  // Reading the version makes this recompute after every frame.
  void props.version
  return props.draft.vertices.map((vertex) => props.project(vertex))
})
const placed = computed(() => screen.value.filter((point) => point.visible))
const outline = computed(() =>
  screen.value.every((point) => point.visible)
    ? screen.value.map((point) => `${point.x},${point.y}`).join(' ')
    : '',
)
</script>

<template>
  <svg class="polygon-overlay" aria-hidden="true">
    <polygon
      v-if="draft.closed && outline"
      :points="outline"
      class="fill"
      :class="mode === 'outside' ? 'remove' : 'keep'"
    />
    <polyline v-else-if="outline" :points="outline" class="edge" :class="{ open: !draft.closed }" />
    <circle
      v-for="(point, index) in placed"
      :key="index"
      :cx="point.x"
      :cy="point.y"
      :r="index === 0 ? 7 : 5"
      class="vertex"
      :class="{ first: index === 0 }"
    />
  </svg>
</template>

<style scoped>
.polygon-overlay {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

.edge {
  fill: none;
  /* --scene-line is set by the stage for the chosen background (darker on light ones). */
  stroke: var(--scene-line, #00e0ff);
  stroke-width: 2;
}

.fill {
  stroke-width: 2;
  stroke-linejoin: round;
}

.fill.keep {
  fill: rgb(0 224 255 / 18%);
  stroke: var(--scene-line, #00e0ff);
}

.fill.remove {
  fill: rgb(255 96 80 / 22%);
  stroke: #ff6050;
}

.vertex {
  fill: var(--scene-line, #00e0ff);
  stroke: var(--scene-halo, #000);
  stroke-width: 1.5;
}

.vertex.first {
  fill: #ffd400;
}
</style>
