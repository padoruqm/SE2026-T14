<script setup lang="ts">
import AppIcon from '@/shared/AppIcon.vue'

import { COLOR_MODE_OPTIONS, type ColorMode } from './colorModes'

const pointSize = defineModel<number>('pointSize', { required: true })
const colorMode = defineModel<ColorMode>('colorMode', { required: true })

withDefaults(defineProps<{ disabledColorModes?: ColorMode[] }>(), {
  disabledColorModes: () => [],
})
defineEmits<{ resetView: [] }>()
</script>

<template>
  <form class="viewer-controls" @submit.prevent>
    <label class="control">
      <span class="control-label">Point size</span>
      <input v-model.number="pointSize" type="range" min="1" max="5" step="0.5" />
      <span class="control-value" aria-hidden="true">{{ pointSize }}</span>
    </label>
    <label class="control">
      <span class="control-label">Color</span>
      <select v-model="colorMode">
        <option
          v-for="option in COLOR_MODE_OPTIONS"
          :key="option.value"
          :value="option.value"
          :disabled="disabledColorModes.includes(option.value)"
        >
          {{ option.label
          }}{{ disabledColorModes.includes(option.value) ? ' (not in this file)' : '' }}
        </option>
      </select>
    </label>
    <button type="button" @click="$emit('resetView')">
      <AppIcon name="reset" />
      Reset view
    </button>
  </form>
</template>

<style scoped>
.viewer-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2) var(--space-4);
  min-width: 0;
}

.control {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
}

.control-label {
  color: var(--color-text-muted);
  font-size: var(--text-sm);
}

.control input[type='range'] {
  width: 7rem;
  min-width: 4rem;
}

.control select {
  width: 10.5rem;
  max-width: 100%;
}

.control-value {
  min-width: 1.75em;
  font-variant-numeric: tabular-nums;
  font-size: var(--text-sm);
}

@media (max-width: 479px) {
  .viewer-controls {
    gap: var(--space-2) var(--space-3);
  }

  .control select {
    width: 8.5rem;
  }
}
</style>
