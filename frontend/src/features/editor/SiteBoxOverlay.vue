<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import type { PotreeViewerHandle } from '@/features/viewer/potreeViewer'

/**
 * The bounding box of the site's cloud, drawn over the 3D view (12 edges and the three sizes),
 * placed again after every frame while it shows.
 */
const props = defineProps<{ handle: PotreeViewerHandle | null }>()

const version = ref(0)
let stop: (() => void) | null = null
watch(
  () => props.handle,
  (handle) => {
    stop?.()
    stop = handle ? handle.onUpdate(() => (version.value += 1)) : null
  },
  { immediate: true },
)
onBeforeUnmount(() => stop?.())

type P = { x: number; y: number; z: number }
const EDGES: [number, number][] = [
  [0, 1],
  [1, 3],
  [3, 2],
  [2, 0],
  [4, 5],
  [5, 7],
  [7, 6],
  [6, 4],
  [0, 4],
  [1, 5],
  [2, 6],
  [3, 7],
]

const drawn = computed(() => {
  void version.value
  const handle = props.handle
  const bounds = handle?.getBounds()
  if (!handle || !bounds) return null
  const { min, max } = bounds
  const corners: P[] = []
  for (const z of [min.z, max.z])
    for (const y of [min.y, max.y]) for (const x of [min.x, max.x]) corners.push({ x, y, z })
  const screen = corners.map((corner) => handle.project(corner))
  const ok = (i: number) => Number.isFinite(screen[i]!.x) && Number.isFinite(screen[i]!.y)
  const lines = EDGES.filter(([a, b]) => ok(a) && ok(b)).map(([a, b]) => ({
    x1: screen[a]!.x,
    y1: screen[a]!.y,
    x2: screen[b]!.x,
    y2: screen[b]!.y,
  }))
  const mid = (a: number, b: number) =>
    ok(a) && ok(b)
      ? { x: (screen[a]!.x + screen[b]!.x) / 2, y: (screen[a]!.y + screen[b]!.y) / 2 }
      : null
  const size = (value: number) => `${value.toFixed(1)} m`
  const labels = [
    { at: mid(0, 1), text: `X ${size(max.x - min.x)}` },
    { at: mid(0, 2), text: `Y ${size(max.y - min.y)}` },
    { at: mid(0, 4), text: `Z ${size(max.z - min.z)}` },
  ].filter((label) => label.at)
  return { lines, labels }
})
</script>

<template>
  <div v-if="drawn" class="site-box" aria-hidden="true">
    <svg class="site-box-svg">
      <line
        v-for="(line, i) in drawn.lines"
        :key="i"
        :x1="line.x1"
        :y1="line.y1"
        :x2="line.x2"
        :y2="line.y2"
      />
    </svg>
    <span
      v-for="label in drawn.labels"
      :key="label.text"
      class="site-box-label"
      :style="{ transform: `translate(${label.at!.x}px, ${label.at!.y}px) translate(-50%, -50%)` }"
      >{{ label.text }}</span
    >
  </div>
</template>

<style scoped>
.site-box {
  position: absolute;
  inset: 0;
  z-index: 1;
  overflow: hidden;
  pointer-events: none;
}
.site-box-svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}
line {
  stroke: var(--scene-line, #00e0ff);
  stroke-width: 1.5;
  stroke-dasharray: 6 4;
  filter: drop-shadow(0 0 1px rgb(0 0 0 / 90%));
}
.site-box-label {
  position: absolute;
  top: 0;
  left: 0;
  padding: 0 5px;
  border-radius: 3px;
  background: rgb(10 12 16 / 78%);
  color: #fff;
  font: 600 11px/1.5 var(--font-mono, monospace);
  white-space: nowrap;
}
</style>
