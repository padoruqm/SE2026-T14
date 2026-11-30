<script setup lang="ts">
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
    <label>
      Point size
      <input v-model.number="pointSize" type="range" min="1" max="5" step="0.5" />
    </label>
    <label>
      Color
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
    <button type="button" @click="$emit('resetView')">Reset view</button>
  </form>
</template>

<style scoped>
.viewer-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 1rem;
  align-items: center;
  margin-bottom: 0.5rem;
}
</style>
