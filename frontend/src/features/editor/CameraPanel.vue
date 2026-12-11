<script setup lang="ts">
import { computed } from 'vue'

import {
  FOV_RANGE,
  type CameraPreset,
  type ControlMode,
  type Projection,
  type ViewerSettings,
} from '@/features/viewer/viewerSettings'

/** The orbit camera: its projection, field of view and the preset views. */
const props = defineProps<{
  controls: ControlMode
  /** Metres per second while flying; null until the viewer has chosen one for the cloud. */
  moveSpeed: number | null
  projection: Projection
  fov: number
  /** The 3D view is not up yet, so there is nothing to steer. */
  disabled?: boolean
}>()

const emit = defineEmits<{
  change: [patch: Partial<ViewerSettings>]
  preset: [preset: CameraPreset]
}>()

const MODES = [
  { value: 'orbit', label: 'Orbit' },
  { value: 'fly', label: 'Fly' },
] as const

// The flying speed on a log scale: from 0.1 to 1000 m/s.
const SPEED_LOG = { min: -1, max: 3, step: 0.05 } as const
const speedPosition = computed(() => Math.log10(Math.max(props.moveSpeed ?? 1, 0.1)))
function onSpeed(event: Event): void {
  const position = Number((event.target as HTMLInputElement).value)
  emit('change', { moveSpeed: Number((10 ** position).toFixed(2)) })
}
const speedText = computed(() => {
  const speed = props.moveSpeed
  if (speed === null) return '-'
  return `${speed < 10 ? speed.toFixed(1) : Math.round(speed)} m/s`
})

const PROJECTIONS = [
  { value: 'perspective', label: 'Perspective' },
  { value: 'orthographic', label: 'Orthographic' },
] as const

const PRESETS = [
  { value: 'top', label: 'Top', key: '1' },
  { value: 'front', label: 'Front', key: '2' },
  { value: 'side', label: 'Side', key: '3' },
  { value: 'extent', label: 'Zoom to extent', key: 'Z' },
  { value: 'reset', label: 'Reset view', key: 'R' },
] as const
</script>

<template>
  <div class="camera-panel">
    <section aria-labelledby="camera-mode">
      <h2 id="camera-mode">Camera <kbd>C</kbd></h2>
      <div class="segmented" role="group" aria-label="Camera mode">
        <button
          v-for="item in MODES"
          :key="item.value"
          type="button"
          :aria-pressed="controls === item.value"
          :disabled="disabled"
          @click="emit('change', { controls: item.value })"
        >
          {{ item.label }}
        </button>
      </div>
      <p v-if="controls === 'orbit'" class="muted hint">
        Drag to turn, right-drag to pan, scroll to zoom, double-click a point to fly to it. Touch:
        one finger turns, two fingers pan, pinch to zoom.
      </p>
      <template v-else>
        <p class="muted hint">
          Drag to look around; <kbd>W</kbd> <kbd>A</kbd> <kbd>S</kbd> <kbd>D</kbd> (or the arrows)
          move, <kbd>R</kbd> rises and <kbd>F</kbd> sinks; scroll changes the speed.
        </p>
        <label class="field">
          <span class="field-label">Speed</span>
          <input
            type="range"
            :min="SPEED_LOG.min"
            :max="SPEED_LOG.max"
            :step="SPEED_LOG.step"
            :value="speedPosition"
            :disabled="disabled"
            @input="onSpeed"
          />
          <span class="field-value">{{ speedText }}</span>
        </label>
      </template>
    </section>

    <section aria-labelledby="camera-projection">
      <h2 id="camera-projection">Projection <kbd>O</kbd></h2>
      <div class="segmented" role="group" aria-label="Projection">
        <button
          v-for="item in PROJECTIONS"
          :key="item.value"
          type="button"
          :aria-pressed="projection === item.value"
          :disabled="disabled"
          @click="emit('change', { projection: item.value })"
        >
          {{ item.label }}
        </button>
      </div>

      <label class="field">
        <span class="field-label">Field of view</span>
        <input
          type="range"
          :min="FOV_RANGE.min"
          :max="FOV_RANGE.max"
          step="1"
          :value="fov"
          :disabled="disabled || projection === 'orthographic'"
          @input="emit('change', { fov: Number(($event.target as HTMLInputElement).value) })"
        />
        <span class="field-value">{{ Math.round(fov) }}°</span>
      </label>
      <p v-if="projection === 'orthographic'" class="muted hint">
        No field of view in orthographic: scroll to zoom.
      </p>
    </section>

    <section aria-labelledby="camera-presets">
      <h2 id="camera-presets">Views</h2>
      <div class="presets">
        <button
          v-for="preset in PRESETS"
          :key="preset.value"
          type="button"
          :disabled="disabled"
          @click="emit('preset', preset.value)"
        >
          {{ preset.label }}
          <kbd v-if="preset.key">{{ preset.key }}</kbd>
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.camera-panel {
  display: flex;
  flex-direction: column;
}

section {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.segmented {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
}

.segmented button:first-child {
  border-radius: var(--radius) 0 0 var(--radius);
}

.segmented button:last-child {
  border-left-width: 0;
  border-radius: 0 var(--radius) var(--radius) 0;
}

.hint {
  font-size: var(--text-sm);
}

.field {
  display: grid;
  grid-template-columns: 7.5rem minmax(0, 1fr) 4.5rem;
  align-items: center;
  gap: var(--space-2);
}

.field-label {
  color: var(--color-text-muted);
  font-size: var(--text-sm);
}

.field-value {
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.presets {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space-2);
}

kbd {
  padding: 0 var(--space-1);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-sm);
  color: var(--color-text-muted);
  font: var(--text-xs) var(--font-mono);
}
</style>
