<script setup lang="ts">
import { ref } from 'vue'

import AppIcon from '@/shared/AppIcon.vue'
import { COMPACT_VIEWPORT, useMediaQuery } from '@/shared/useMediaQuery'

import { CLASSIFICATION_LEGEND } from './classificationLegend'

// Starts closed where the legend would cover too much of the canvas.
const open = ref(!useMediaQuery(COMPACT_VIEWPORT).value)
</script>

<template>
  <section class="classification-legend" aria-labelledby="classification-legend-title">
    <h2 id="classification-legend-title">
      <button
        type="button"
        class="toggle"
        :aria-expanded="open"
        aria-controls="classification-legend-list"
        @click="open = !open"
      >
        Classification
        <AppIcon name="chevron" :size="14" :class="{ collapsed: !open }" />
      </button>
    </h2>
    <ul v-show="open" id="classification-legend-list">
      <li v-for="entry in CLASSIFICATION_LEGEND" :key="entry.code ?? 'other'">
        <span class="swatch" :style="{ backgroundColor: entry.color }" aria-hidden="true" />
        <span class="code">{{ entry.code }}</span>
        {{ entry.label }}
      </li>
    </ul>
  </section>
</template>

<style scoped>
.classification-legend {
  min-width: 11.5rem;
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-lg);
  background: var(--color-overlay);
  backdrop-filter: blur(6px);
  font-size: var(--text-sm);
}

h2 {
  font-size: var(--text-sm);
}

.toggle {
  width: 100%;
  justify-content: space-between;
  min-height: 2rem;
  padding: 0 var(--space-3);
  border: 0;
  background: transparent;
  font-weight: 600;
}

.collapsed {
  transform: rotate(-90deg);
}

ul {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  max-height: 50vh;
  padding: 0 var(--space-3) var(--space-3);
  overflow-y: auto;
  list-style: none;
}

li {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.swatch {
  flex: none;
  width: 0.75rem;
  height: 0.75rem;
  border: 1px solid rgb(255 255 255 / 35%);
  border-radius: 2px;
}

.code {
  min-width: 1.25em;
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
  text-align: right;
}
</style>
