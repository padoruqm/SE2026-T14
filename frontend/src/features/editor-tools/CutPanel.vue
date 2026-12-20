<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'

import {
  createBoxSection,
  defaultBoxFields,
  fieldsToDraft,
  fieldsToOp,
  parseBoxDraft,
  type BoxDraft,
  type BoxFieldKey,
  type BoxSection,
} from './boxSection'
import { getPotree, resolveViewer } from './potree'
import type { EditorToolProps } from './props'
import { addOp, validateOp, type Recipe } from './recipe'
import SaveStatus from './SaveStatus.vue'
import ToolIcon from './ToolIcon.vue'
import { useRecipe } from './useRecipe'
import { useViewerCloud } from './useViewerCloud'
import { useTabHold } from '@/features/editor/tabLock'
import { clipToBox } from './clipPreview'

const props = defineProps<EditorToolProps>()
const emit = defineEmits<{ 'recipe-changed': [recipe: Recipe] }>()

const { saveState, error, update, clearError, store } = useRecipe(() => props.siteId)

const viewer = computed(() => resolveViewer(props.viewer))
const { cloud, bounds } = useViewerCloud(viewer)

const FIELD_GROUPS: { title: string; fields: [BoxFieldKey, string, string][] }[] = [
  {
    title: 'Centre (m)',
    fields: [
      ['centerX', 'X', '0.1'],
      ['centerY', 'Y', '0.1'],
      ['centerZ', 'Z', '0.1'],
    ],
  },
  {
    title: 'Size (m)',
    fields: [
      ['sizeX', 'X', '0.1'],
      ['sizeY', 'Y', '0.1'],
      ['sizeZ', 'Z', '0.1'],
    ],
  },
]

const draft = reactive<BoxDraft>(
  fieldsToDraft({ center: [0, 0, 0], size: [0, 0, 0], rotationDeg: 0 }),
)
const parsed = computed(() => parseBoxDraft(draft))
const active = ref<BoxSection | null>(null)
const added = ref(false)
const notice = ref<string | null>(null)

const ready = computed(() => !!cloud.value && !!getPotree())
useTabHold('cut', () => !!active.value, 'Add or cancel the crop box')

function startBox(): void {
  const current = viewer.value
  const potree = getPotree()
  if (!current || !potree || !bounds.value || props.readonly) {
    notice.value = 'The point cloud is still loading. Try again in a moment.'
    return
  }
  notice.value = null
  added.value = false
  const start = defaultBoxFields(bounds.value)
  Object.assign(draft, fieldsToDraft(start))
  active.value = createBoxSection(current, potree, start, (fields) =>
    Object.assign(draft, fieldsToDraft(fields)),
  )
}

function removeBox(): void {
  const current = viewer.value
  const potree = getPotree()
  if (active.value && current && potree) clipToBox(current, potree, active.value.volume, false)
  active.value?.dispose()
  active.value = null
}

// Live clipping: while the box is out, the points outside it are hidden at once.
const clipping = ref(true)
watch([active, clipping], ([section, on]) => {
  const current = viewer.value
  const potree = getPotree()
  if (section && current && potree) clipToBox(current, potree, section.volume, on)
})

// Typed values move the box in the 3D view at once.
function onField(key: BoxFieldKey, event: Event): void {
  draft[key] = (event.target as HTMLInputElement).value
  const { fields } = parsed.value
  if (fields) active.value?.write(fields)
}

function cancel(): void {
  removeBox()
  notice.value = null
}

function apply(): void {
  const { fields } = parsed.value
  if (!fields || !active.value || props.readonly) return
  const op = fieldsToOp(fields)
  const problems = validateOp(op)
  if (problems.length > 0) {
    notice.value = problems[0]!
    return
  }
  if (update((current) => addOp(current, op))) {
    emit('recipe-changed', store.value.recipe.value)
    removeBox()
    added.value = true
    notice.value = null
  }
}

// A box belongs to one viewer and one site.
watch([viewer, () => props.siteId, () => props.readonly], removeBox)
onBeforeUnmount(removeBox)

defineExpose({ startBox, cancel, apply })
</script>

<template>
  <section class="cut-panel" aria-labelledby="cut-heading">
    <h2 id="cut-heading">Box section</h2>
    <p class="muted explain">
      Keep only the points inside a box. Drag the coloured balls on the box faces to resize it, the
      bars to move it and the arc to turn it.
    </p>

    <div v-if="!active" class="start">
      <button type="button" class="primary" :disabled="readonly || !ready" @click="startBox">
        <ToolIcon name="box" :size="16" />
        Add box section
      </button>
      <p v-if="readonly" class="muted hint">View only: the recipe is locked.</p>
      <p v-else-if="!ready" class="muted hint">Waiting for the point cloud to load.</p>
      <p v-else-if="added" class="muted hint" role="status">
        Box added to the recipe. Add another or rebuild the site.
      </p>
    </div>

    <form v-else class="fields" aria-label="Box section values" @submit.prevent="apply">
      <fieldset v-for="group in FIELD_GROUPS" :key="group.title">
        <legend>{{ group.title }}</legend>
        <label v-for="[key, label, step] in group.fields" :key="key" class="num">
          <span>{{ label }}</span>
          <input
            type="number"
            :step="step"
            :value="draft[key]"
            :aria-label="`${group.title.replace(' (m)', '')} ${label}`"
            @input="onField(key, $event)"
          />
        </label>
      </fieldset>
      <fieldset>
        <legend>Rotation about the vertical axis</legend>
        <label class="num">
          <span>Angle (°)</span>
          <input
            type="number"
            step="1"
            :value="draft.rotation"
            aria-label="Rotation angle in degrees"
            @input="onField('rotation', $event)"
          />
        </label>
      </fieldset>

      <label class="clip-toggle">
        <input v-model="clipping" type="checkbox" />
        Hide the points outside the box now (before the rebuild)
      </label>

      <p v-if="parsed.error" class="error-text hint" role="alert">{{ parsed.error }}</p>

      <div class="actions">
        <button type="submit" class="primary" :disabled="!parsed.fields">
          <ToolIcon name="check" :size="14" />
          Apply box
        </button>
        <button type="button" @click="cancel">
          <ToolIcon name="close" :size="14" />
          Cancel
        </button>
      </div>
      <p class="muted hint">
        Apply adds a "keep inside" step to the recipe. Cancel removes the box from the view.
      </p>
    </form>
    <p v-if="notice" class="error-text hint" role="alert">{{ notice }}</p>

    <SaveStatus :state="saveState" :error="error" @dismiss="clearError" />
  </section>
</template>

<style scoped>
.clip-toggle {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-sm);
}

.cut-panel {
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

.start {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-2);
}

.fields {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

fieldset {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin: 0;
  padding: var(--space-2) var(--space-3) var(--space-3);
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
}

legend {
  padding: 0 var(--space-1);
  font-size: var(--text-sm);
  font-weight: 600;
}

.num {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  min-width: 0;
}

.num span {
  flex: none;
  min-width: 1.5rem;
  color: var(--color-text-muted);
  font-size: var(--text-sm);
}

.num input {
  width: 100%;
  min-width: 0;
}

.actions {
  display: flex;
  gap: var(--space-2);
}
</style>
