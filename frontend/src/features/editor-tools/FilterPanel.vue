<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import { CLASS_OPTIONS, CLASS_PRESETS, isPresetActive, togglePreset } from './classes'
import type { EditorToolProps } from './props'
import {
  findOp,
  formatClassList,
  normalizeClasses,
  parseClassList,
  removeOp,
  upsertClassFilter,
  type ClassFilterOp,
  type Recipe,
} from './recipe'
import SaveStatus from './SaveStatus.vue'
import { useRecipe } from './useRecipe'
import { useTabHold } from '@/features/editor/tabLock'
import { showOnly, type ClassKey, type ClassVisibility } from '@/features/viewer/classVisibility'

const props = defineProps<
  EditorToolProps & {
    /** The step that keeps what "Show classes" shows in the 3D view; null hides the shortcut. */
    fromView?: ClassFilterOp | null
  }
>()
const emit = defineEmits<{
  'recipe-changed': [recipe: Recipe]
  /** What the chosen classes would keep, for the 3D view to show at once (null: no filter). */
  preview: [visibility: ClassVisibility | null]
}>()

const { recipe, saveState, error, update, clearError, store } = useRecipe(() => props.siteId)

const selected = ref<number[]>([])
const excludeOverlap = ref(false)
const listText = ref('')
const listError = ref(false)

const applied = computed<ClassFilterOp | null>(() => {
  const index = findOp(recipe.value, 'classFilter')
  const op = recipe.value.ops[index]
  return op?.type === 'classFilter' ? op : null
})

function setSelected(codes: number[]): void {
  selected.value = normalizeClasses(codes)
  listText.value = formatClassList(selected.value)
  listError.value = false
}

// Start from the filter the recipe already has, and follow it when it changes elsewhere.
watch(
  applied,
  (op) => {
    setSelected(op?.keep ?? [])
    excludeOverlap.value = op?.excludeOverlap ?? false
  },
  { immediate: true },
)

const dirty = computed(() => {
  const op = applied.value
  if (!op) return selected.value.length > 0 || excludeOverlap.value
  return (
    op.excludeOverlap !== excludeOverlap.value ||
    formatClassList(op.keep) !== formatClassList(selected.value)
  )
})
const canApply = computed(() => !props.readonly && selected.value.length > 0 && dirty.value)
useTabHold('filter', () => !props.readonly && dirty.value, 'Apply or revert the filter')

// The 3D view drops the points the filter would drop, already while it is pending.
watch(
  [selected, excludeOverlap],
  ([codes, overlap]) => {
    if (!codes.length) return emit('preview', null)
    const keys: ClassKey[] = codes.filter((code) => code <= 18 && !(overlap && code === 12))
    if (codes.some((code) => code > 18)) keys.push('others')
    emit('preview', showOnly(keys))
  },
  { immediate: true },
)
onBeforeUnmount(() => emit('preview', null))

function toggleClass(code: number, checked: boolean): void {
  setSelected(checked ? [...selected.value, code] : selected.value.filter((c) => c !== code))
}

function onListInput(event: Event): void {
  const text = (event.target as HTMLInputElement).value
  listText.value = text
  const codes = parseClassList(text)
  listError.value = codes === null
  if (codes) selected.value = codes
}

function apply(): void {
  if (!canApply.value) return
  const op: ClassFilterOp = {
    type: 'classFilter',
    keep: [...selected.value],
    excludeOverlap: excludeOverlap.value,
  }
  if (update((current) => upsertClassFilter(current, op))) {
    emit('recipe-changed', store.value.recipe.value)
  }
}

function removeFilter(): void {
  const index = findOp(recipe.value, 'classFilter')
  if (props.readonly || index === -1) return
  if (update((current) => removeOp(current, index)))
    emit('recipe-changed', store.value.recipe.value)
}

// Fill the form from the view; the person still applies it, as with a preset.
function useShownClasses(): void {
  const op = props.fromView
  if (!op || props.readonly) return
  setSelected(op.keep)
  excludeOverlap.value = op.excludeOverlap
}

function revert(): void {
  setSelected(applied.value?.keep ?? [])
  excludeOverlap.value = applied.value?.excludeOverlap ?? false
}
</script>

<template>
  <section class="filter-panel" aria-labelledby="filter-heading">
    <h2 id="filter-heading">Keep classes in the build</h2>
    <p class="muted explain">
      Keep only the checked classes; points in every other class are left out when the site is
      rebuilt. To only hide classes in the 3D view, use Show classes in the Display tab.
    </p>

    <div v-if="fromView && !readonly" class="from-view" data-testid="filter-from-view">
      <span class="hint">Shown in the 3D view: {{ formatClassList(fromView.keep) }}</span>
      <button type="button" @click="useShownClasses">Use the classes shown in the view</button>
    </div>

    <div class="presets" role="group" aria-label="Presets">
      <button
        v-for="preset in CLASS_PRESETS"
        :key="preset.id"
        type="button"
        :aria-pressed="isPresetActive(preset, selected)"
        :disabled="readonly"
        :title="`Classes ${formatClassList(preset.classes)}`"
        @click="setSelected(togglePreset(preset, selected))"
      >
        {{ preset.label }}
      </button>
    </div>

    <fieldset class="classes" :disabled="readonly">
      <legend class="sr-only">Classes to keep</legend>
      <label v-for="option in CLASS_OPTIONS" :key="option.code" class="class-row">
        <input
          type="checkbox"
          :checked="selected.includes(option.code)"
          @change="toggleClass(option.code, ($event.target as HTMLInputElement).checked)"
        />
        <span class="swatch" :style="{ backgroundColor: option.color }" aria-hidden="true" />
        <span class="code">{{ option.code }}</span>
        <span class="label">{{ option.label }}</span>
      </label>
    </fieldset>

    <label class="list-field">
      <span class="field-label">Class list</span>
      <input
        type="text"
        inputmode="numeric"
        :value="listText"
        :disabled="readonly"
        :aria-invalid="listError"
        aria-describedby="filter-list-hint"
        placeholder="2, 3-5, 9"
        @input="onListInput"
      />
    </label>
    <p id="filter-list-hint" class="hint" :class="listError ? 'error-text' : 'muted'">
      {{
        listError
          ? 'Use class numbers from 0 to 255 and ranges, for example 2, 3-5, 9.'
          : 'Numbers and ranges. Use it for classes that are not listed above.'
      }}
    </p>

    <label class="overlap">
      <input v-model="excludeOverlap" type="checkbox" :disabled="readonly" />
      <span>
        Exclude overlap points (LAS 1.2 class 12)
        <span class="hint muted">
          Drops points flagged as overlap between flight lines, whatever their class.
        </span>
      </span>
    </label>

    <div class="actions">
      <button type="button" class="primary" :disabled="!canApply" @click="apply">
        {{ applied ? 'Update filter' : 'Apply filter' }}
      </button>
      <button type="button" :disabled="!dirty" @click="revert">Revert</button>
      <button v-if="applied && !readonly" type="button" class="ghost" @click="removeFilter">
        Remove filter
      </button>
    </div>
    <p v-if="!readonly && selected.length === 0" class="hint muted">
      Choose at least one class to apply the filter.
    </p>

    <SaveStatus :state="saveState" :error="error" @dismiss="clearError" />
  </section>
</template>

<style scoped>
.filter-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

h2 {
  font-size: var(--text-lg);
}

.explain,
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
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 0;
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
  min-height: 1.625rem;
  font-size: var(--text-sm);
  cursor: pointer;
}

.class-row input,
.overlap input {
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
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.list-field {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}

.field-label {
  font-size: var(--text-sm);
  font-weight: 600;
}

.overlap {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  cursor: pointer;
}

.overlap input {
  margin-top: 0.2rem;
}

.overlap .hint {
  display: block;
}

.from-view {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border: 1px dashed var(--color-border-strong);
  border-radius: var(--radius);
}

.from-view button {
  min-height: 1.75rem;
  font-size: var(--text-sm);
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
</style>
