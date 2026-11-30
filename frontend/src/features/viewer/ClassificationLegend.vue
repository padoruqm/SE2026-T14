<script setup lang="ts">
import { CLASSIFICATION_LEGEND } from './classificationLegend'
</script>

<template>
  <section class="classification-legend" aria-labelledby="classification-legend-title">
    <h2 id="classification-legend-title">Classification</h2>
    <ul>
      <li v-for="entry in CLASSIFICATION_LEGEND" :key="entry.code ?? 'other'">
        <span class="swatch" :style="{ backgroundColor: entry.color }" aria-hidden="true" />
        <span v-if="entry.code !== null" class="code">{{ entry.code }}</span>
        {{ entry.label }}
      </li>
    </ul>
  </section>
</template>

<style scoped>
.classification-legend {
  margin-bottom: 0.5rem;
}

h2 {
  font-size: 1rem;
  margin: 0 0 0.25rem;
}

ul {
  display: flex;
  flex-wrap: wrap;
  gap: 0.25rem 1rem;
  margin: 0;
  padding: 0;
  list-style: none;
}

.swatch {
  display: inline-block;
  width: 0.9em;
  height: 0.9em;
  margin-right: 0.35em;
  border: 1px solid #888;
  vertical-align: -0.1em;
}

.code {
  color: #555;
  margin-right: 0.25em;
}
</style>
