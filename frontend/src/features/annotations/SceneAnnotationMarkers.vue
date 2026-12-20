<script setup lang="ts">
import { computed } from 'vue'

import type { Vec3 } from '@/features/measure'

import { isMeasurement } from './api'
import type { ScenePlacement } from './scene'

interface ScreenPoint {
  x: number
  y: number
  visible: boolean
}

/**
 * Annotation pins over the 3D view: HTML placed at the projected world position (the same way as
 * the measure overlay), so they look like the map pins and take taps on a tablet. They are drawn
 * over the cloud whatever is in front of them, like Potree's own annotations.
 */
const props = withDefaults(
  defineProps<{
    placements: readonly ScenePlacement[]
    project: (point: Vec3) => ScreenPoint
    /** Changes whenever the view moves, so the pins are placed again. */
    version: number
    selectedId?: string | null
    /** A point picked for a new annotation, drawn while its form is open. */
    pending?: Vec3 | null
  }>(),
  { selectedId: null, pending: null },
)
const emit = defineEmits<{ select: [id: string] }>()

const pins = computed(() => {
  void props.version
  return props.placements.flatMap((placement) => {
    const screen = props.project(placement.point)
    return screen.visible ? [{ placement, x: screen.x, y: screen.y }] : []
  })
})

const pendingScreen = computed(() => {
  void props.version
  if (!props.pending) return null
  const screen = props.project(props.pending)
  return screen.visible ? screen : null
})
</script>

<template>
  <div class="scene-markers" data-testid="scene-markers">
    <button
      v-for="{ placement, x, y } in pins"
      :key="placement.annotation.id"
      type="button"
      class="scene-marker"
      :class="{
        selected: placement.annotation.id === selectedId,
        'no-height': !placement.heightKnown,
        measure: isMeasurement(placement.annotation),
      }"
      :style="{ transform: `translate(${x - 20}px, ${y - 40}px)` }"
      :aria-label="`Annotation ${placement.annotation.title}`"
      :aria-pressed="placement.annotation.id === selectedId"
      :data-annotation="placement.annotation.id"
      :title="
        placement.heightKnown
          ? placement.annotation.title
          : `${placement.annotation.title} (no height: drawn at the middle height of the site)`
      "
      @click="emit('select', placement.annotation.id)"
    >
      <span class="pin" aria-hidden="true" />
      <span class="label">{{ placement.annotation.title }}</span>
    </button>
    <span
      v-if="pendingScreen"
      class="scene-marker pending"
      :style="{ transform: `translate(${pendingScreen.x - 20}px, ${pendingScreen.y - 40}px)` }"
      aria-hidden="true"
    >
      <span class="pin" />
    </span>
  </div>
</template>

<style scoped>
.scene-markers {
  position: absolute;
  inset: 0;
  overflow: hidden;
  pointer-events: none;
}

/* A 40 px touch target whose bottom middle is the projected point: the pin's tip sits there and
   the label runs to the right. */
.scene-marker {
  position: absolute;
  top: 0;
  left: 0;
  display: block;
  width: 40px;
  height: 40px;
  min-height: 0;
  padding: 0;
  border: 0;
  border-radius: 0;
  background: none;
  pointer-events: auto;
  /* A pinch that starts on a pin must not zoom the page (the canvas below has none too). */
  touch-action: none;
}

.scene-marker:hover:not(:disabled) {
  background: none;
}

.pin {
  position: absolute;
  top: 16px;
  left: 10px;
  width: 20px;
  height: 20px;
  border: 2px solid #fff;
  border-radius: 50% 50% 50% 0;
  background: #ff3d9a;
  box-shadow: 0 1px 4px rgb(0 0 0 / 60%);
  transform: rotate(-45deg);
}

.scene-marker.measure .pin {
  border-color: #1a1a1a;
  border-radius: 2px;
  background: #ffc400;
  transform: rotate(45deg) scale(0.8);
}

.scene-marker.measure .label {
  border-color: #ffc400;
}

.scene-marker.no-height .pin {
  border-style: dashed;
  background: rgb(255 61 154 / 55%);
}

.label {
  position: absolute;
  top: 12px;
  left: 34px;
  max-width: 14rem;
  padding: 1px var(--space-2);
  overflow: hidden;
  border: 1px solid rgb(255 255 255 / 25%);
  border-radius: 999px;
  background: rgb(13 16 21 / 82%);
  color: #fff;
  font-size: var(--text-xs);
  font-weight: 600;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.scene-marker.selected .pin {
  border-color: #ffd400;
  transform: rotate(-45deg) scale(1.2);
}

.scene-marker.selected .label {
  border-color: #ff3d9a;
}

.scene-marker:focus-visible {
  box-shadow: none;
}

.scene-marker:focus-visible .pin {
  box-shadow: var(--focus-ring);
}

.scene-marker.pending .pin {
  border-color: #ffd400;
  background: #ff3d9a;
  animation: pending-pulse 1s ease-in-out infinite alternate;
}

/* On a touch screen only the pin takes taps: a pan or pinch that starts on a long label goes to
   the cloud underneath instead of being lost. */
@media (pointer: coarse) {
  .label {
    pointer-events: none;
  }
}

@keyframes pending-pulse {
  to {
    opacity: 0.55;
  }
}

@media (prefers-reduced-motion: reduce) {
  .scene-marker.pending .pin {
    animation: none;
  }
}
</style>
