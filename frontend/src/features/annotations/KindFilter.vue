<script setup lang="ts">
import { computed } from 'vue'

import type { Annotation } from './api'
import { kindCounts, type KindFilter } from './filter'

/** All · Points · Distances · Areas, with counts. Hidden while every annotation is a point. */
const props = defineProps<{ annotations: readonly Annotation[] }>()
const kind = defineModel<KindFilter>({ default: 'all' })

const OPTIONS: { id: KindFilter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'point', label: 'Points' },
  { id: 'line', label: 'Distances' },
  { id: 'polygon', label: 'Areas' },
]
const counts = computed(() => kindCounts(props.annotations))
const needed = computed(() => counts.value.line + counts.value.polygon > 0 || kind.value !== 'all')
</script>

<template>
  <div v-if="needed" class="kind-filter" role="radiogroup" aria-label="Kind of annotation">
    <button
      v-for="option in OPTIONS"
      :key="option.id"
      type="button"
      role="radio"
      class="kind"
      :aria-checked="kind === option.id"
      :disabled="option.id !== 'all' && counts[option.id] === 0 && kind !== option.id"
      @click="kind = option.id"
    >
      {{ option.label }} <span class="count">{{ counts[option.id] }}</span>
    </button>
  </div>
</template>

<style scoped>
.kind-filter {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.kind {
  min-height: 0;
  padding: 2px var(--space-2);
  border-radius: 999px;
  font-size: var(--text-xs);
}

.kind[aria-checked='true'] {
  border-color: #ff3d9a;
  background: rgb(255 61 154 / 16%);
  color: var(--color-text);
}

.count {
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
}
</style>
