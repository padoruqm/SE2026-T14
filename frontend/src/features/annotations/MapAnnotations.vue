<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import ConfirmDialog from '@/features/map/ConfirmDialog.vue'
import L from '@/features/map/leaflet'
import { NARROW_VIEWPORT, useMediaQuery } from '@/shared/useMediaQuery'

import AnnotationDetails from './AnnotationDetails.vue'
import AnnotationDialog from './AnnotationDialog.vue'
import AnnotationMarkers from './AnnotationMarkers.vue'
import { annotationErrorField, describeAnnotationError, type AnnotationField } from './errors'
import { flyToAnnotation } from './flyTo'
import { draftFrom, type DraftValues } from './form'
import type { AnnotationStore } from './useAnnotations'

/**
 * Annotations on the project map: markers with a details popup, the "add" mode that places a new
 * one where the map is clicked, and the dialogs to create, edit and delete. Read-only for
 * viewers and for editors without the lock.
 */
const props = withDefaults(
  defineProps<{
    map: L.Map | null
    store: AnnotationStore
    readonly: boolean
    siteNames?: Record<string, string>
  }>(),
  { siteNames: () => ({}) },
)
const adding = defineModel<boolean>('adding', { default: false })

const { items, selectedId, selected, editor, deleteTarget, focusRequest } = props.store
const narrow = useMediaQuery(NARROW_VIEWPORT)

const busy = ref(false)
const formError = ref<string | null>(null)
const formErrorField = ref<AnnotationField | null>(null)
const deleteError = ref<string | null>(null)
const notice = ref<string | null>(null)

const pending = computed(() =>
  editor.value?.mode === 'create' ? { lon: editor.value.lon, lat: editor.value.lat } : null,
)
const initialDraft = computed(() =>
  editor.value?.mode === 'edit' ? draftFrom(editor.value.annotation) : null,
)

// The details popup: one Leaflet popup whose content is rendered by Vue (teleported below).
const popupContent = document.createElement('div')
let popup: L.Popup | null = null
let shownId: string | null = null

function closePopup(): void {
  if (popup && props.map?.hasLayer(popup)) props.map.closePopup(popup)
}

async function showPopup(): Promise<void> {
  const map = props.map
  const annotation = selected.value
  if (!map || !annotation) {
    closePopup()
    return
  }
  popup ??= L.popup({
    className: 'ann-popup',
    minWidth: 260,
    maxWidth: 340,
    autoPanPadding: [24, 24],
    offset: [0, -32],
  }).on('remove', () => {
    // Closed by its button or a click on the map: the selection goes with it.
    if (selectedId.value === shownId) props.store.select(null)
  })
  shownId = annotation.id
  // Above a bottom sheet only part of the map shows: the popup scrolls instead of overflowing.
  const covered = coveredBottom()
  popup.options.maxHeight = covered ? Math.max(140, map.getSize().y - covered - 110) : undefined
  popup.setLatLng([annotation.lat, annotation.lon]).setContent(popupContent)
  if (!map.hasLayer(popup)) popup.openOn(map)
  await nextTick()
  popup.update()
}

/** On a narrow screen the open side panel is a bottom sheet over the map (see MapSidePanel). */
function coveredBottom(): number {
  if (!narrow.value) return 0
  const sheet = document.getElementById('map-side-panel')
  return sheet && !sheet.hidden ? sheet.getBoundingClientRect().height : 0
}

function flyToSelected(): void {
  if (props.map && selected.value) flyToAnnotation(props.map, selected.value, coveredBottom())
}

watch(
  () => [selected.value, props.map] as const,
  () => void showPopup(),
)
watch(focusRequest, () => flyToSelected())

// Placing a new annotation: the next click on the map opens the form at that spot.
function onMapClick(event: L.LeafletMouseEvent): void {
  if (!adding.value || props.readonly) return
  const { lat, lng } = event.latlng.wrap()
  adding.value = false
  props.store.select(null)
  props.store.startCreate(lng, lat)
}

function applyAdding(): void {
  const map = props.map
  if (!map) return
  map.getContainer().classList.toggle('ann-adding', adding.value)
  map.off('click', onMapClick)
  if (adding.value) {
    closePopup()
    map.on('click', onMapClick)
  }
}

watch(() => [adding.value, props.map] as const, applyAdding, { immediate: true })

watch(
  () => props.readonly,
  (readonly) => {
    if (!readonly) return
    adding.value = false
    props.store.closeDialogs()
  },
  { immediate: true },
)

// A dialog opened from anywhere (popup or side panel) starts without the last failure.
watch(editor, () => {
  formError.value = null
  formErrorField.value = null
})
watch(deleteTarget, () => (deleteError.value = null))

function closeEditor(): void {
  if (!busy.value) editor.value = null
}

function closeDelete(): void {
  if (!busy.value) deleteTarget.value = null
}

async function submit(values: DraftValues): Promise<void> {
  const current = editor.value
  if (!current || props.readonly) return
  busy.value = true
  formError.value = null
  formErrorField.value = null
  try {
    if (current.mode === 'create') {
      const created = await props.store.create({
        title: values.title,
        lon: current.lon,
        lat: current.lat,
        ...(values.note === null ? {} : { note: values.note }),
        ...(values.attributes === null ? {} : { attributes: values.attributes }),
      })
      notice.value = `Annotation “${created.title}” added.`
    } else {
      const updated = await props.store.update(current.annotation.id, values)
      notice.value = `Annotation “${updated.title}” saved.`
    }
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

let noticeTimer: ReturnType<typeof setTimeout> | undefined
watch(notice, (message) => {
  clearTimeout(noticeTimer)
  if (message) noticeTimer = setTimeout(() => (notice.value = null), 4000)
})

function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape') return
  if (adding.value) adding.value = false
  else if (selectedId.value) props.store.select(null)
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  clearTimeout(noticeTimer)
  props.map?.off('click', onMapClick)
  props.map?.getContainer().classList.remove('ann-adding')
  closePopup()
})
</script>

<template>
  <AnnotationMarkers
    :map="map"
    :annotations="items"
    :selected-id="selectedId"
    :pending="pending"
    @select="store.select($event)"
  />

  <Teleport :to="popupContent">
    <AnnotationDetails
      v-if="selected"
      :annotation="selected"
      :can-edit="!readonly"
      :site-name="selected.siteId ? (siteNames[selected.siteId] ?? null) : null"
      @edit="store.startEdit"
      @remove="store.askDelete"
      @close="store.select(null)"
    />
  </Teleport>

  <p v-if="adding" class="ann-chip hint" role="status" data-testid="annotation-hint">
    Click the map where the annotation goes. Press Esc to cancel.
  </p>
  <p v-else-if="notice" class="ann-chip success" role="status">{{ notice }}</p>

  <Teleport to="body">
    <template v-if="!readonly">
      <AnnotationDialog
        v-if="editor"
        :key="editor.mode === 'edit' ? editor.annotation.id : 'create'"
        :mode="editor.mode"
        :position="pending"
        :initial="initialDraft"
        :busy="busy"
        :error="formError"
        :error-field="formErrorField"
        @submit="submit"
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
        Delete “{{ deleteTarget.title }}”? It is removed for everyone, and from later KML and CSV
        exports. This cannot be undone.
      </ConfirmDialog>
    </template>
  </Teleport>
</template>

<style scoped>
.ann-chip {
  position: absolute;
  bottom: var(--space-6);
  left: 50%;
  z-index: 800;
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

.ann-chip.hint {
  top: var(--space-3);
  bottom: auto;
  border-color: #ff3d9a;
}

.ann-chip.success {
  border-color: var(--color-success);
}
</style>

<style>
.leaflet-container.ann-adding,
.leaflet-container.ann-adding .leaflet-interactive,
.leaflet-container.ann-adding .leaflet-grab {
  cursor: crosshair !important;
}

.ann-popup .leaflet-popup-content-wrapper {
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
  box-shadow: 0 8px 24px rgb(0 0 0 / 50%);
  color: var(--color-text);
}

.ann-popup .leaflet-popup-content {
  margin: var(--space-3) var(--space-4);
  font: var(--text-sm) / 1.45 var(--font-sans);
}

.ann-popup .leaflet-popup-tip {
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
}

.ann-popup a.leaflet-popup-close-button {
  top: var(--space-1);
  right: var(--space-1);
  color: var(--color-text-muted);
}

.ann-popup a.leaflet-popup-close-button:hover {
  color: var(--color-text);
}
</style>
