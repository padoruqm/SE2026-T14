<script setup lang="ts">
import { computed, reactive, ref } from 'vue'

import MapIcon from '@/features/map/MapIcon.vue'
import ModalDialog from '@/features/map/ModalDialog.vue'

import type { AnnotationField } from './errors'
import {
  ATTRIBUTES_MAX,
  NOTE_MAX,
  TITLE_MAX,
  emptyDraft,
  validateDraft,
  type AnnotationDraft,
  type DraftErrors,
  type DraftValues,
} from './form'
import { formatLonLat } from './format'
import { formatScenePoint } from './scene'

const props = withDefaults(
  defineProps<{
    mode: 'create' | 'edit'
    /** Where a new annotation goes, shown so the person can check the click. */
    position?: { lon: number; lat: number } | null
    /** Where a new annotation picked in 3D goes, in the site's CRS. */
    point?: { x: number; y: number; z: number; crs: string } | null
    /** A measurement being saved: what it measured, shown above the form. */
    measurement?: string | null
    initial?: AnnotationDraft | null
    busy?: boolean
    error?: string | null
    errorField?: AnnotationField | null
  }>(),
  {
    position: null,
    point: null,
    measurement: null,
    initial: null,
    busy: false,
    error: null,
    errorField: null,
  },
)
const emit = defineEmits<{ submit: [values: DraftValues]; close: [] }>()

const start = props.initial ?? emptyDraft()
const draft = reactive<AnnotationDraft>({
  title: start.title,
  note: start.note,
  attributes: start.attributes.map((row) => ({ ...row })),
})
const errors = ref<DraftErrors>({ rows: {} })
const tried = ref(false)

const titleId = `ann-title-${Math.random().toString(36).slice(2, 8)}`
const noteId = `${titleId}-note`

function addRow(): void {
  draft.attributes.push({ key: '', value: '' })
}

function removeRow(index: number): void {
  draft.attributes.splice(index, 1)
  if (tried.value) errors.value = validateDraft(draft).errors
}

function onInput(): void {
  if (tried.value) errors.value = validateDraft(draft).errors
}

function submit(): void {
  tried.value = true
  const result = validateDraft(draft)
  errors.value = result.errors
  if (result.values && !props.busy) emit('submit', result.values)
}

const titleError = computed(
  () => errors.value.title ?? (props.errorField === 'title' ? props.error : null),
)
</script>

<template>
  <ModalDialog
    :title="
      measurement ? 'Save measurement' : mode === 'create' ? 'New annotation' : 'Edit annotation'
    "
    width="30rem"
    :dismissible="!busy"
    @close="emit('close')"
  >
    <form :id="`${titleId}-form`" class="ann-form" novalidate @submit.prevent="submit">
      <p v-if="measurement" class="position muted" data-testid="measurement-summary">
        {{ measurement }}
      </p>
      <p v-else-if="position" class="position muted">
        At <span class="mono">{{ formatLonLat(position.lon, position.lat) }}</span> (lon, lat). The
        server adds x and y in the project CRS.
      </p>
      <p v-else-if="point" class="position muted" data-testid="picked-point">
        At <span class="mono">{{ formatScenePoint(point) }}</span> ({{ point.crs }}), the point
        picked in 3D. The server adds lon and lat.
      </p>

      <label class="field" :for="titleId">
        <span>Title <span class="muted">(required)</span></span>
        <input
          :id="titleId"
          v-model="draft.title"
          type="text"
          :maxlength="TITLE_MAX + 20"
          autocomplete="off"
          :aria-invalid="titleError ? 'true' : undefined"
          :aria-describedby="titleError ? `${titleId}-error` : undefined"
          @input="onInput"
        />
        <span v-if="titleError" :id="`${titleId}-error`" class="error-text field-error">
          {{ titleError }}
        </span>
      </label>

      <label class="field" :for="noteId">
        <span>Note <span class="muted">(optional)</span></span>
        <textarea
          :id="noteId"
          v-model="draft.note"
          rows="3"
          :aria-invalid="errors.note ? 'true' : undefined"
          @input="onInput"
        />
        <span v-if="errors.note" class="error-text field-error">{{ errors.note }}</span>
        <span v-else-if="draft.note.length > NOTE_MAX * 0.9" class="muted field-error">
          {{ draft.note.length }} / {{ NOTE_MAX }}
        </span>
      </label>

      <fieldset class="attributes">
        <legend>Attributes <span class="muted">(optional)</span></legend>
        <p v-if="!draft.attributes.length" class="muted hint">
          Name and value pairs, for example <span class="mono">material = sandstone</span>.
        </p>
        <div
          v-for="(row, index) in draft.attributes"
          :key="index"
          class="attr-row"
          :data-testid="`attribute-row-${index}`"
        >
          <input
            v-model="row.key"
            type="text"
            placeholder="Name"
            :aria-label="`Attribute ${index + 1} name`"
            :aria-invalid="errors.rows[index] ? 'true' : undefined"
            @input="onInput"
          />
          <input
            v-model="row.value"
            type="text"
            placeholder="Value"
            :aria-label="`Attribute ${index + 1} value`"
            @input="onInput"
          />
          <button
            type="button"
            class="ghost icon-only"
            :aria-label="`Remove attribute ${index + 1}`"
            @click="removeRow(index)"
          >
            <MapIcon name="close" :size="14" />
          </button>
          <span v-if="errors.rows[index]" class="error-text row-error">{{
            errors.rows[index]
          }}</span>
        </div>
        <span v-if="errors.attributes" class="error-text">{{ errors.attributes }}</span>
        <button
          type="button"
          class="ghost add-row"
          :disabled="draft.attributes.length >= ATTRIBUTES_MAX"
          @click="addRow"
        >
          <MapIcon name="plus" :size="14" />
          Add attribute
        </button>
      </fieldset>

      <p v-if="error && errorField !== 'title'" class="error-text" role="alert">{{ error }}</p>
      <p v-else-if="error" class="sr-only" role="alert">{{ error }}</p>
    </form>

    <template #footer>
      <button type="button" :disabled="busy" @click="emit('close')">Cancel</button>
      <button type="submit" class="primary" :form="`${titleId}-form`" :disabled="busy">
        {{
          busy
            ? 'Saving…'
            : measurement
              ? 'Save as annotation'
              : mode === 'create'
                ? 'Add annotation'
                : 'Save changes'
        }}
      </button>
    </template>
  </ModalDialog>
</template>

<style scoped>
.ann-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.position {
  font-size: var(--text-sm);
}

.mono {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  color: var(--color-text);
}

.field {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  font-weight: 500;
}

.field input,
.field textarea {
  width: 100%;
}

textarea {
  min-height: 4.5rem;
  padding: var(--space-2);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius);
  background: var(--color-bg);
  color: var(--color-text);
  font: inherit;
  resize: vertical;
}

[aria-invalid='true'] {
  border-color: var(--color-danger);
}

.field-error {
  font-size: var(--text-sm);
  font-weight: 400;
}

.attributes {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  border: 0;
}

.attributes legend {
  margin-bottom: var(--space-1);
  padding: 0;
  font-weight: 500;
}

.hint {
  font-size: var(--text-sm);
}

.attr-row {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 3fr) auto;
  gap: var(--space-2);
  align-items: center;
}

.row-error {
  grid-column: 1 / -1;
  font-size: var(--text-sm);
}

.icon-only {
  min-width: var(--control-h);
  padding: 0;
}

.add-row {
  align-self: flex-start;
  padding: 0 var(--space-2);
  color: var(--color-accent);
}
</style>
