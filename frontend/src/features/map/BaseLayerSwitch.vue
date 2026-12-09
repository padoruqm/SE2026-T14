<script setup lang="ts">
import { BASE_LAYERS, type BaseLayerId } from './baseMap'

/** The OpenStreetMap / Esri switch of the map toolbars. */
const model = defineModel<BaseLayerId>({ required: true })
</script>

<template>
  <div class="segmented" role="group" aria-label="Base layer">
    <button
      v-for="(layer, key) in BASE_LAYERS"
      :key="key"
      type="button"
      :aria-pressed="model === key"
      @click="model = key"
    >
      {{ layer.label }}
    </button>
  </div>
</template>

<style scoped>
.segmented {
  display: inline-flex;
}

.segmented button {
  border-radius: 0;
}

.segmented button:first-child {
  border-radius: var(--radius) 0 0 var(--radius);
}

.segmented button:last-child {
  margin-left: -1px;
  border-radius: 0 var(--radius) var(--radius) 0;
}
</style>
