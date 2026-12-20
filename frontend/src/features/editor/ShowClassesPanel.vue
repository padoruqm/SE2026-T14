<script setup lang="ts">
import { computed, ref } from 'vue'

import {
  CLASS_VIEW_PRESETS,
  allVisible,
  applyClassPreset,
  classRows,
  hiddenCount,
  invertClasses,
  isKeyVisible,
  matchingPreset,
  presentClasses,
  showOnly,
  toggleClass,
  type ClassCounts,
  type ClassRow,
  type ClassVisibility,
} from '@/features/viewer/classVisibility'

const props = defineProps<{
  visibility: ClassVisibility
  /** Points per class in the current build; null until known or when the octree has none. */
  counts: ClassCounts | null
  disabled?: boolean
}>()

const emit = defineEmits<{
  'update:visibility': [visibility: ClassVisibility]
}>()

const showMore = ref(false)
const groups = computed(() => classRows(props.counts))
const rows = computed(() =>
  showMore.value ? [...groups.value.present, ...groups.value.more] : groups.value.present,
)
const present = computed(() => presentClasses(props.counts))
const activePreset = computed(() => matchingPreset(props.visibility))
const summary = computed(() => {
  const codes = present.value
  if (!codes) {
    return activePreset.value?.id === 'all' ? 'All classes shown.' : 'Some classes are hidden.'
  }
  const hidden = hiddenCount(props.visibility, codes)
  return hidden === 0
    ? `All ${codes.length} classes of this site shown.`
    : `${codes.length - hidden} of ${codes.length} classes of this site shown.`
})

function set(visibility: ClassVisibility): void {
  emit('update:visibility', visibility)
}

function formatCount(count: number | null): string {
  return count === null ? '' : count.toLocaleString('en-US')
}

function rowLabel(row: ClassRow): string {
  return row.code === null ? `${row.label} (codes 19 to 255)` : row.label
}
</script>

<template>
  <section class="show-classes" aria-labelledby="show-classes-heading">
    <h2 id="show-classes-heading">Show classes</h2>
    <p class="muted hint">
      View only: hidden classes are not drawn in any colour mode and cannot be picked. Nothing is
      saved to the site, the build or the exports.
    </p>

    <div class="presets" role="group" aria-label="Show classes presets">
      <button
        v-for="preset in CLASS_VIEW_PRESETS"
        :key="preset.id"
        type="button"
        :aria-pressed="activePreset?.id === preset.id"
        :disabled="disabled"
        @click="set(applyClassPreset(preset))"
      >
        {{ preset.label }}
      </button>
      <button type="button" :disabled="disabled" @click="set(invertClasses(visibility))">
        Invert
      </button>
    </div>

    <fieldset class="classes" :disabled="disabled">
      <legend class="sr-only">Classes shown in the 3D view</legend>
      <div v-for="row in rows" :key="row.key" class="class-row">
        <label>
          <input
            type="checkbox"
            :checked="isKeyVisible(visibility, row.key)"
            @change="set(toggleClass(visibility, row.key))"
          />
          <span class="swatch" :style="{ backgroundColor: row.color }" aria-hidden="true" />
          <span class="code">{{ row.code }}</span>
          <span class="label">{{ rowLabel(row) }}</span>
          <span class="count">{{ formatCount(row.count) }}</span>
        </label>
        <button
          type="button"
          class="only"
          :aria-label="`Show only ${rowLabel(row)}`"
          @click="set(showOnly([row.key]))"
        >
          only
        </button>
      </div>
      <button
        v-if="groups.more.length > 0"
        type="button"
        class="more"
        :aria-expanded="showMore"
        @click="showMore = !showMore"
      >
        {{
          showMore
            ? 'Only the classes in this site'
            : `All standard classes (${groups.more.length} not in this site)`
        }}
      </button>
    </fieldset>
    <p class="summary" role="status">
      {{ summary }}
      <button
        v-if="activePreset?.id !== 'all'"
        type="button"
        class="link"
        :disabled="disabled"
        @click="set(allVisible())"
      >
        Show all
      </button>
    </p>
  </section>
</template>

<style scoped>
.show-classes {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.hint {
  font-size: var(--text-sm);
}

.presets {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.presets button {
  min-height: 1.75rem;
  padding: 0 var(--space-2);
  border-radius: 999px;
  font-size: var(--text-sm);
}

.classes {
  display: flex;
  flex-direction: column;
  margin: 0;
  padding: var(--space-1) var(--space-3);
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
  background: var(--color-surface);
}

.class-row {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.class-row label {
  display: flex;
  flex: 1;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
  min-height: 1.625rem;
  font-size: var(--text-sm);
  cursor: pointer;
}

.class-row input {
  flex: none;
  accent-color: var(--color-accent);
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

.label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.count {
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
}

.only {
  min-height: 1.375rem;
  padding: 0 var(--space-2);
  border-color: transparent;
  background: transparent;
  color: var(--color-text-muted);
  font-size: var(--text-xs);
}

.only:hover,
.only:focus-visible {
  border-color: var(--color-border-strong);
  color: var(--color-text);
}

.more {
  min-height: 1.75rem;
  border: 0;
  background: transparent;
  color: var(--color-accent);
  font-size: var(--text-xs);
}

.summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-sm);
}

.link {
  min-height: 0;
  padding: 0;
  border: 0;
  background: none;
  color: var(--color-accent);
  font-size: var(--text-sm);
}
</style>
