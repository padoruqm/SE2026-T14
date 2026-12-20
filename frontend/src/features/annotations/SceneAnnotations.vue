<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import ConfirmDialog from '@/features/map/ConfirmDialog.vue'
import MapIcon from '@/features/map/MapIcon.vue'
import type { PotreeViewerHandle } from '@/features/viewer/potreeViewer'

import AnnotationDetails from './AnnotationDetails.vue'
import AnnotationDialog from './AnnotationDialog.vue'
import SceneAnnotationMarkers from './SceneAnnotationMarkers.vue'
import SceneAnnotationShapes from './SceneAnnotationShapes.vue'
import { annotationErrorField, describeAnnotationError, type AnnotationField } from './errors'
import { draftFrom, type DraftValues } from './form'
import { goToDistance, type SceneSite, type ScenePlacement } from './scene'
import type { AnnotationStore } from './useAnnotations'
import type { SceneAnnotate } from './useSceneAnnotate'

/**
 * Annotations in the 3D editor: the pins over the cloud, the details card of the selected one,
 * picking a new one (`annotate`), the create, edit and delete dialogs, and "go to" (the camera
 * flies to the selection when the list asks). Read-only turns off every write.
 */
const props = withDefaults(
  defineProps<{
    store: AnnotationStore
    annotate: SceneAnnotate
    handle: PotreeViewerHandle | null
    site: SceneSite
    placements: readonly ScenePlacement[]
    readonly: boolean
    siteNames?: Record<string, string>
  }>(),
  { siteNames: () => ({}) },
)

const { selectedId, selected, editor, deleteTarget, focusRequest } = props.store
const { adding, pending } = props.annotate

// Pins are placed again after every frame, only while there is a pin to place.
const version = ref(0)
let stopUpdates: (() => void) | null = null
watch(
  () => [props.handle, props.placements.length > 0 || !!pending.value] as const,
  ([handle, needed]) => {
    stopUpdates?.()
    stopUpdates = handle && needed ? handle.onUpdate(() => (version.value += 1)) : null
  },
  { immediate: true },
)

function project(point: { x: number; y: number; z: number }) {
  return props.handle?.project(point) ?? { x: NaN, y: NaN, visible: false }
}

// Picking: the next click on the cloud gives the position of the new annotation.
let stopPicking: (() => void) | null = null
watch(
  () => [adding.value && !props.readonly, props.handle] as const,
  ([armed, handle]) => {
    stopPicking?.()
    stopPicking = null
    if (armed && handle) {
      props.store.select(null)
      stopPicking = handle.picking.claim('annotate', {
        onClick: (event) => {
          const hit = event.pick()
          if (hit) props.annotate.pick(hit, props.site)
        },
        // Another tool or a tab change took the clicks.
        onRelease: () => {
          stopPicking = null
          props.annotate.cancel()
        },
      })
    }
  },
  { immediate: true },
)

const placementOfSelected = computed(() =>
  props.placements.find((placement) => placement.annotation.id === selectedId.value),
)

function flyToSelected(): void {
  const placement = placementOfSelected.value
  if (placement) props.handle?.flyTo(placement.point, goToDistance(props.site))
}
watch(focusRequest, flyToSelected)

const busy = ref(false)
const formError = ref<string | null>(null)
const formErrorField = ref<AnnotationField | null>(null)
const deleteError = ref<string | null>(null)
const notice = ref<string | null>(null)

const editing = computed(() => (editor.value?.mode === 'edit' ? editor.value.annotation : null))
const initialDraft = computed(() => (editing.value ? draftFrom(editing.value) : null))

watch(editor, () => {
  formError.value = null
  formErrorField.value = null
})
watch(deleteTarget, () => (deleteError.value = null))

watch(
  () => props.readonly,
  (readonly) => {
    if (!readonly) return
    props.annotate.cancel()
    props.store.closeDialogs()
  },
  { immediate: true },
)

async function submitCreate(values: DraftValues): Promise<void> {
  if (props.readonly) return
  const created = await props.annotate.submit(values)
  if (created) notice.value = `Annotation “${created.title}” added.`
}

async function submitEdit(values: DraftValues): Promise<void> {
  const target = editing.value
  if (!target || props.readonly) return
  busy.value = true
  formError.value = null
  formErrorField.value = null
  try {
    const updated = await props.store.update(target.id, values)
    notice.value = `Annotation “${updated.title}” saved.`
    editor.value = null
  } catch (failure) {
    formError.value = describeAnnotationError(failure)
    formErrorField.value = annotationErrorField(failure)
  } finally {
    busy.value = false
  }
}

async function confirmDelete(): Promise<void> {
  const target = deleteTarget.value
  if (!target || props.readonly) return
  busy.value = true
  deleteError.value = null
  try {
    await props.store.remove(target.id)
    deleteTarget.value = null
    notice.value = `Annotation “${target.title}” deleted.`
  } catch (failure) {
    deleteError.value = describeAnnotationError(failure)
  } finally {
    busy.value = false
  }
}

function closeEditor(): void {
  if (!busy.value) editor.value = null
}

function closeDelete(): void {
  if (!busy.value) deleteTarget.value = null
}

let noticeTimer: ReturnType<typeof setTimeout> | undefined
watch(notice, (message) => {
  clearTimeout(noticeTimer)
  if (message) noticeTimer = setTimeout(() => (notice.value = null), 4000)
})

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape') return
  if (adding.value) props.annotate.cancel()
  else if (selectedId.value) props.store.select(null)
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  clearTimeout(noticeTimer)
  stopUpdates?.()
  stopPicking?.()
})
</script>

<template>
  <SceneAnnotationShapes
    :placements="placements"
    :project="project"
    :version="version"
    :selected-id="selectedId"
    @select="store.select($event)"
  />
  <SceneAnnotationMarkers
    :placements="placements"
    :project="project"
    :version="version"
    :selected-id="selectedId"
    :pending="pending"
    @select="store.select($event)"
  />

  <div
    v-if="selected && placementOfSelected"
    class="scene-card"
    role="region"
    aria-label="Annotation details"
    data-testid="scene-annotation-details"
  >
    <button
      type="button"
      class="ghost close"
      aria-label="Close the annotation details"
      @click="store.select(null)"
    >
      <MapIcon name="close" :size="16" />
    </button>
    <p v-if="!placementOfSelected.heightKnown" class="no-height muted">
      No height stored: the pin is drawn at the middle height of the site.
    </p>
    <AnnotationDetails
      :annotation="selected"
      :can-edit="!readonly"
      :site-name="selected.siteId ? (siteNames[selected.siteId] ?? null) : null"
      @edit="store.startEdit"
      @remove="store.askDelete"
      @close="store.select(null)"
    />
  </div>

  <p v-if="adding" class="scene-chip hint" role="status" data-testid="scene-annotate-hint">
    Click a point of the cloud where the annotation goes. Esc cancels.
  </p>
  <p v-else-if="notice" class="scene-chip success" role="status">{{ notice }}</p>

  <Teleport to="body">
    <template v-if="!readonly">
      <AnnotationDialog
        v-if="pending"
        key="create-3d"
        mode="create"
        :point="pending"
        :busy="annotate.busy.value"
        :error="annotate.error.value"
        :error-field="annotate.errorField.value"
        @submit="submitCreate"
        @close="annotate.cancel()"
      />
      <AnnotationDialog
        v-else-if="editing"
        :key="editing.id"
        mode="edit"
        :initial="initialDraft"
        :busy="busy"
        :error="formError"
        :error-field="formErrorField"
        @submit="submitEdit"
        @close="closeEditor"
      />
      <ConfirmDialog
        v-if="deleteTarget"
        title="Delete annotation"
        confirm-label="Delete annotation"
        :busy="busy"
        :error="deleteError"
        @confirm="confirmDelete"
        @close="closeDelete"
      >
        Delete “{{ deleteTarget.title }}”? It is removed for everyone, from the map and from later
        KML and CSV exports. This cannot be undone.
      </ConfirmDialog>
    </template>
  </Teleport>
</template>

<style scoped>
.scene-card {
  position: absolute;
  top: var(--space-3);
  right: var(--space-3);
  z-index: 3;
  width: min(20rem, calc(100% - 2 * var(--space-3)));
  max-height: calc(100% - 2 * var(--space-3));
  padding: var(--space-3) var(--space-4);
  overflow-y: auto;
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
  box-shadow: 0 8px 24px rgb(0 0 0 / 50%);
}

.close {
  position: absolute;
  top: var(--space-1);
  right: var(--space-1);
  min-width: 2.5rem;
  min-height: 2.5rem;
  padding: 0;
  color: var(--color-text-muted);
}

.scene-card :deep(.ann-title) {
  padding-right: 2.25rem;
}

.no-height {
  margin-bottom: var(--space-2);
  font-size: var(--text-xs);
}

.scene-chip {
  position: absolute;
  bottom: var(--space-6);
  left: 50%;
  z-index: 3;
  max-width: calc(100% - 2 * var(--space-3));
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  background: var(--color-overlay);
  box-shadow: 0 4px 16px rgb(0 0 0 / 40%);
  color: var(--color-text);
  font-size: var(--text-sm);
  transform: translateX(-50%);
  backdrop-filter: blur(6px);
}

.scene-chip.hint {
  top: var(--space-3);
  bottom: auto;
  border-color: #ff3d9a;
}

.scene-chip.success {
  border-color: var(--color-success);
}
</style>
