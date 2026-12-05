<script setup lang="ts">
import AppIcon from '@/shared/AppIcon.vue'
import { onScopeDispose, reactive, watch } from 'vue'

import type { PotreeViewerHandle } from '@/features/viewer/potreeViewer'

import {
  budgetFill,
  createFpsMeter,
  formatFps,
  formatHeap,
  formatPoints,
  readHeap,
} from './perfStats'

const props = defineProps<{ handle: PotreeViewerHandle | null }>()
defineEmits<{ close: [] }>()

const REFRESH_MS = 500
const meter = createFpsMeter()
const shown = reactive({
  fps: '-',
  visible: '-',
  budget: '-',
  fill: 0,
  heap: 'n/a',
  nodes: '-',
  loaded: '-',
  cloudMemory: '-',
})

function refresh(): void {
  shown.fps = formatFps(meter.fps())
  shown.heap = formatHeap(readHeap())
  const stats = props.handle?.getStats()
  shown.visible = stats ? formatPoints(stats.visiblePoints) : '-'
  shown.budget = stats ? formatPoints(stats.pointBudget) : '-'
  shown.fill = stats ? budgetFill(stats.visiblePoints, stats.pointBudget) : 0
  shown.nodes = stats?.loadedNodes !== undefined ? formatPoints(stats.loadedNodes) : '-'
  shown.loaded = stats?.loadedPoints !== undefined ? formatPoints(stats.loadedPoints) : '-'
  shown.cloudMemory =
    stats?.loadedBytes !== undefined ? `${(stats.loadedBytes / 1048576).toFixed(1)} MB` : '-'
}

let stopFrames: (() => void) | null = null
watch(
  () => props.handle,
  (handle) => {
    stopFrames?.()
    meter.reset()
    stopFrames = handle?.onUpdate(() => meter.tick(performance.now())) ?? null
  },
  { immediate: true },
)

refresh()
const timer = setInterval(refresh, REFRESH_MS)
onScopeDispose(() => {
  clearInterval(timer)
  stopFrames?.()
})
</script>

<template>
  <aside class="perf" aria-label="Performance" role="status">
    <div class="perf-head">
      <h2>Performance</h2>
      <button
        type="button"
        class="ghost"
        aria-label="Close performance panel"
        @click="$emit('close')"
      >
        <AppIcon name="close" />
      </button>
    </div>
    <dl>
      <dt>FPS</dt>
      <dd data-test="fps">{{ shown.fps }}</dd>
      <dt>Visible points</dt>
      <dd data-test="visible">{{ shown.visible }}</dd>
      <dt>Point budget</dt>
      <dd data-test="budget">{{ shown.budget }}</dd>
      <dt>Loaded nodes</dt>
      <dd data-test="nodes">{{ shown.nodes }}</dd>
      <dt>Loaded points</dt>
      <dd data-test="loaded">{{ shown.loaded }}</dd>
      <dt title="The point buffers of the loaded nodes: about what the cloud takes on the GPU">
        Cloud memory
      </dt>
      <dd data-test="cloud-memory">{{ shown.cloudMemory }}</dd>
      <dt>JS heap (MB)</dt>
      <dd data-test="heap">{{ shown.heap }}</dd>
    </dl>
    <div
      class="meter"
      role="meter"
      aria-label="Point budget in use"
      aria-valuemin="0"
      aria-valuemax="100"
      :aria-valuenow="Math.round(shown.fill * 100)"
    >
      <span :style="{ width: `${shown.fill * 100}%` }" />
    </div>
  </aside>
</template>

<style scoped>
.perf {
  min-width: 13rem;
  padding: var(--space-2) var(--space-3) var(--space-3);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-lg);
  background: var(--color-overlay);
  font-size: var(--text-sm);
}

.perf-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

h2 {
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.perf-head button {
  min-height: 1.5rem;
  padding: 0 var(--space-2);
}

dl {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: var(--space-1) var(--space-4);
  font-variant-numeric: tabular-nums;
}

dt {
  color: var(--color-text-muted);
}

dd {
  text-align: right;
}

.meter {
  height: 4px;
  margin-top: var(--space-2);
  border-radius: 2px;
  background: var(--color-surface-hover);
  overflow: hidden;
}

.meter span {
  display: block;
  height: 100%;
  background: var(--color-accent);
}
</style>
