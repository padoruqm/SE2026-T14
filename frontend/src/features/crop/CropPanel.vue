<script setup lang="ts">
import { computed, reactive, watch } from 'vue'

import {
  CROP_ERROR_MESSAGES,
  isFiniteBounds,
  normalizeBounds,
  type CropBounds,
  type CropError,
} from './cropBounds'

const props = defineProps<{
  picking: boolean
  /** Corners picked so far (0 to 2). */
  cornerCount: number
  /** The region as selected, valid or not. */
  selection: CropBounds | null
  /** The valid box that would be sent, after reordering and clamping. */
  bounds: CropBounds | null
  error: CropError | null
  crs: string | null
}>()

const emit = defineEmits<{
  togglePicking: []
  change: [bounds: CropBounds]
  clear: []
}>()

const FIELDS = [
  ['minX', 'Min X'],
  ['maxX', 'Max X'],
  ['minY', 'Min Y'],
  ['maxY', 'Max Y'],
  ['minZ', 'Min Z'],
  ['maxZ', 'Max Z'],
] as const

// What the user is typing. Kept as text so a half-typed number is not rewritten.
const draft = reactive<Record<keyof CropBounds, string>>({
  minX: '',
  minY: '',
  minZ: '',
  maxX: '',
  maxY: '',
  maxZ: '',
})

watch(
  () => props.selection,
  (selection) => {
    for (const [key] of FIELDS) draft[key] = selection ? String(selection[key]) : ''
  },
  { immediate: true },
)

const hasSelection = computed(() => props.selection !== null || props.cornerCount > 0)
const clamped = computed(() => {
  const { bounds, selection } = props
  if (!bounds || !selection || !isFiniteBounds(selection)) return false
  const wanted = normalizeBounds(selection)
  return FIELDS.some(([key]) => bounds[key] !== wanted[key])
})

function commit(): void {
  const values = FIELDS.map(([key]) => [key, String(draft[key]).trim()] as const)
  // Wait until every field has something in it.
  if (values.some(([, text]) => text === '')) return
  const next = Object.fromEntries(values.map(([key, text]) => [key, Number(text)])) as unknown
  emit('change', next as CropBounds)
}
</script>

<template>
  <section class="crop-panel" aria-labelledby="crop-heading">
    <h2 id="crop-heading">Crop region</h2>

    <div class="crop-actions">
      <button type="button" :aria-pressed="picking" @click="emit('togglePicking')">
        {{ picking ? 'Stop picking' : 'Pick region' }}
      </button>
      <button v-if="hasSelection" type="button" @click="emit('clear')">Clear</button>
    </div>

    <p v-if="picking" class="crop-instruction">
      {{
        cornerCount === 0
          ? 'Click one corner of the region in the viewer.'
          : 'Click the opposite corner.'
      }}
    </p>

    <p v-if="crs" class="muted">Coordinates are world coordinates ({{ crs }}).</p>
    <p v-else class="muted">Coordinates are world coordinates.</p>

    <fieldset class="crop-fields">
      <legend class="sr-only">Region bounds</legend>
      <label v-for="[key, label] in FIELDS" :key="key">
        <span>{{ label }}</span>
        <input v-model="draft[key]" type="number" step="any" @change="commit" />
      </label>
    </fieldset>

    <p v-if="error" role="alert" class="error-text">{{ CROP_ERROR_MESSAGES[error] }}</p>

    <div role="status" class="crop-status">
      <template v-if="bounds">
        <p v-if="clamped" class="crop-clamped">The region was cut to the point cloud.</p>
        <dl class="crop-result">
          <dt>Min</dt>
          <dd>{{ bounds.minX }}, {{ bounds.minY }}, {{ bounds.minZ }}</dd>
          <dt>Max</dt>
          <dd>{{ bounds.maxX }}, {{ bounds.maxY }}, {{ bounds.maxZ }}</dd>
        </dl>
      </template>
    </div>
  </section>
</template>

<style scoped>
.crop-panel {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: var(--space-3);
}

.crop-panel h2 {
  margin-bottom: 0;
}

.crop-actions {
  display: flex;
  gap: var(--space-2);
}

.crop-instruction {
  color: var(--color-accent);
}

.crop-fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-2) var(--space-3);
  min-width: 0;
  margin: 0;
  padding: 0;
  border: 0;
}

.crop-fields label {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  color: var(--color-text-muted);
  font-size: var(--text-xs);
}

.crop-fields input {
  width: 100%;
  min-width: 0;
  color: var(--color-text);
  font-size: var(--text-sm);
}

.crop-status {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

/* Stays in the page as a live region without adding a gap while empty. */
.crop-status:empty {
  position: absolute;
}

.crop-clamped {
  color: var(--color-warning);
}

.crop-result {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: var(--space-1) var(--space-3);
  padding: var(--space-3);
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
  background: var(--color-bg);
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
}

.crop-result dt {
  color: var(--color-text-muted);
}

.crop-result dd {
  overflow-wrap: anywhere;
  text-align: right;
}
</style>
