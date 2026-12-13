<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'

import { pickingServiceFor, type PickingPotree } from '@/features/viewer/pickingService'
import { projectToScreen } from '@/features/viewer/projection'

import { pickWorldPoint } from './picking'
import PolygonOverlay from './PolygonOverlay.vue'
import {
  addVertex,
  canClose,
  closeDraft,
  draftToOp,
  emptyDraft,
  isNearPoint,
  undoVertex,
  type PolygonDraft,
} from './polygonDraft'
import {
  getPotree,
  onViewerUpdate,
  resolveViewer,
  type PotreeViewerLike,
  type Vec3Like,
} from './potree'
import type { EditorToolProps } from './props'
import { addOp, validateOp, type PolygonMode, type Recipe } from './recipe'
import SaveStatus from './SaveStatus.vue'
import ToolIcon from './ToolIcon.vue'
import { useRecipe } from './useRecipe'
import { useViewerCloud } from './useViewerCloud'
import { useTabHold } from '@/features/editor/tabLock'
import { clipToPolygon } from './clipPreview'

const props = defineProps<EditorToolProps>()
const emit = defineEmits<{ 'recipe-changed': [recipe: Recipe] }>()

const { saveState, error, update, clearError, store } = useRecipe(() => props.siteId)

const viewer = computed(() => resolveViewer(props.viewer))
const { cloud, bounds } = useViewerCloud(viewer)

const drawing = ref(false)
const draft = ref<PolygonDraft>(emptyDraft())
// Removing what is inside is the common use (outliers), so it is the default.
const mode = ref<PolygonMode>('outside')
const limitHeight = ref(false)
const minZ = ref('')
const maxZ = ref('')
const notice = ref<string | null>(null)
const added = ref(false)
const version = ref(0)
const host = shallowRef<HTMLElement | null>(null)

let stopClicks: (() => void) | null = null
let stopUpdates: (() => void) | null = null

const closed = computed(() => draft.value.closed)
const ready = computed(() => !!cloud.value && !!getPotree())
useTabHold(
  'polygon',
  () => drawing.value || draft.value.vertices.length > 0,
  'Add or clear the polygon',
)

function project(vertex: Vec3Like) {
  const current = viewer.value
  if (!current) return { x: NaN, y: NaN, visible: false }
  const canvas = current.renderer.domElement
  return projectToScreen(
    vertex,
    current.scene.getActiveCamera(),
    canvas.clientWidth,
    canvas.clientHeight,
  )
}

function mountOverlayHost(current: PotreeViewerLike): void {
  const canvas = current.renderer.domElement
  const parent = canvas.parentElement
  if (!parent) return
  if (getComputedStyle(parent).position === 'static') parent.style.position = 'relative'
  const element = document.createElement('div')
  element.className = 'polygon-overlay-host'
  element.style.cssText = 'position:absolute;inset:0;pointer-events:none;overflow:hidden'
  parent.append(element)
  host.value = element
  stopUpdates = onViewerUpdate(current, () => (version.value += 1))
}

function unmountOverlayHost(): void {
  stopUpdates?.()
  stopUpdates = null
  host.value?.remove()
  host.value = null
}

function onCanvasClick(mouse: { x: number; y: number }): void {
  const current = viewer.value
  const potree = getPotree()
  if (!current || !potree || draft.value.closed) return
  const first = draft.value.vertices[0]
  if (first && canClose(draft.value) && isNearPoint(mouse, project(first))) {
    close()
    return
  }
  const middle = bounds.value ? (bounds.value.min[2] + bounds.value.max[2]) / 2 : null
  const point = pickWorldPoint(current, potree, mouse, middle)
  if (!point) return
  draft.value = addVertex(draft.value, point)
  notice.value = null
}

function start(): void {
  const current = viewer.value
  if (!current || props.readonly || !ready.value) return
  reset()
  drawing.value = true
  added.value = false
  if (bounds.value) {
    minZ.value = String(Math.floor(bounds.value.min[2] * 100) / 100)
    maxZ.value = String(Math.ceil(bounds.value.max[2] * 100) / 100)
  }
  mountOverlayHost(current)
  // The polygon owns the clicks from the first vertex until it is applied or cancelled
  // (clicks on a closed outline are ignored); another tool taking them cancels the drawing.
  stopClicks = pickingServiceFor(current, getPotree() as unknown as PickingPotree).claim(
    'polygon',
    { onClick: ({ mouse }) => onCanvasClick(mouse), onRelease: reset },
  )
}

function stopDrawing(): void {
  const stop = stopClicks
  stopClicks = null
  stop?.()
}

function reset(): void {
  stopDrawing()
  unmountOverlayHost()
  drawing.value = false
  draft.value = emptyDraft()
  limitHeight.value = false
  notice.value = null
}

function close(): void {
  if (!canClose(draft.value)) return
  draft.value = closeDraft(draft.value)
}

function undo(): void {
  draft.value = undoVertex(draft.value)
}

function topView(): void {
  viewer.value?.setTopView?.()
}

function zRange(): { minZ: number; maxZ: number } | null {
  if (!limitHeight.value) return null
  return { minZ: Number(minZ.value), maxZ: Number(maxZ.value) }
}

const problems = computed(() => {
  if (!draft.value.closed) return []
  return validateOp(draftToOp(draft.value, mode.value, zRange()))
})

function apply(): void {
  if (!draft.value.closed || props.readonly || problems.value.length > 0) return
  const op = draftToOp(draft.value, mode.value, zRange())
  if (update((current) => addOp(current, op))) {
    emit('recipe-changed', store.value.recipe.value)
    reset()
    added.value = true
  }
}

// Live clipping: once the polygon is closed, the points it would remove are hidden at once
// (in plan view: a height limit only applies at the rebuild).
const clipping = ref(true)
let unclip: (() => void) | null = null
watch([() => draft.value, mode, clipping], ([current, keep, on]) => {
  unclip?.()
  unclip = null
  const target = viewer.value
  const potree = getPotree()
  if (!on || !current.closed || !target || !potree) return
  unclip = clipToPolygon(
    target,
    potree,
    current.vertices.map((vertex) => [vertex.x, vertex.y] as [number, number]),
    keep === 'inside' ? 'inside' : 'outside',
  )
})
onBeforeUnmount(() => {
  unclip?.()
  unclip = null
})

watch([viewer, () => props.siteId, () => props.readonly], reset)
onBeforeUnmount(reset)

defineExpose({ start, apply })
</script>

<template>
  <section class="polygon-panel" aria-labelledby="polygon-heading">
    <h2 id="polygon-heading">Polygon cut</h2>
    <p class="muted explain">
      Outline an area from above. Remove the points inside it (outliers, noise) or keep only them.
    </p>

    <div v-if="!drawing" class="start">
      <div class="row">
        <button type="button" class="primary" :disabled="readonly || !ready" @click="start">
          <ToolIcon name="polygon" :size="16" />
          Draw polygon
        </button>
        <button v-if="viewer?.setTopView" type="button" :disabled="!ready" @click="topView">
          Top view
        </button>
      </div>
      <p v-if="readonly" class="muted hint">View only: the recipe is locked.</p>
      <p v-else-if="!ready" class="muted hint">Waiting for the point cloud to load.</p>
      <p v-else-if="added" class="muted hint" role="status">
        Polygon added to the recipe. Draw another or rebuild the site.
      </p>
    </div>

    <template v-else>
      <p v-if="!closed" class="hint instruction" role="status">
        Click in the 3D view to place vertices
        <span class="count">({{ draft.vertices.length }} so far)</span>. Click the yellow first
        vertex or press Close to finish.
      </p>
      <p v-else class="hint instruction" role="status">
        Polygon closed with {{ draft.vertices.length }} vertices. Choose what to do with it.
      </p>

      <div class="row">
        <button v-if="!closed" type="button" :disabled="!canClose(draft)" @click="close">
          <ToolIcon name="check" :size="14" />
          Close polygon
        </button>
        <button type="button" :disabled="draft.vertices.length === 0" @click="undo">
          <ToolIcon name="undo" :size="14" />
          {{ closed ? 'Reopen' : 'Undo last vertex' }}
        </button>
        <button type="button" @click="reset">
          <ToolIcon name="close" :size="14" />
          Cancel
        </button>
        <button v-if="viewer?.setTopView" type="button" @click="topView">Top view</button>
      </div>

      <form v-if="closed" class="options" @submit.prevent="apply">
        <fieldset class="modes">
          <legend>What to do</legend>
          <label class="mode">
            <input v-model="mode" type="radio" name="polygon-mode" value="outside" />
            <span>
              <strong>Remove inside</strong>
              <span class="muted">Deletes the points inside the polygon, keeps the rest.</span>
            </span>
          </label>
          <label class="mode">
            <input v-model="mode" type="radio" name="polygon-mode" value="inside" />
            <span>
              <strong>Keep inside</strong>
              <span class="muted">Keeps only the points inside, removes everything outside.</span>
            </span>
          </label>
        </fieldset>

        <label class="clip-toggle">
          <input v-model="clipping" type="checkbox" />
          Hide the points it removes now (before the rebuild)
        </label>

        <fieldset class="height">
          <legend class="sr-only">Height range</legend>
          <label class="limit">
            <input v-model="limitHeight" type="checkbox" />
            Only count points in a height range
          </label>
          <div v-if="limitHeight" class="range">
            <label>
              <span>From Z (m)</span>
              <input v-model="minZ" type="number" step="0.1" aria-label="Minimum height" />
            </label>
            <label>
              <span>To Z (m)</span>
              <input v-model="maxZ" type="number" step="0.1" aria-label="Maximum height" />
            </label>
          </div>
        </fieldset>

        <p v-for="problem in problems" :key="problem" class="error-text hint" role="alert">
          {{ problem }}
        </p>

        <div class="row">
          <button type="submit" class="primary" :disabled="problems.length > 0">
            <ToolIcon name="check" :size="14" />
            Apply polygon
          </button>
        </div>
      </form>
    </template>
    <p v-if="notice" class="error-text hint" role="alert">{{ notice }}</p>

    <SaveStatus :state="saveState" :error="error" @dismiss="clearError" />

    <Teleport v-if="host" :to="host">
      <PolygonOverlay :draft="draft" :mode="mode" :project="project" :version="version" />
    </Teleport>
  </section>
</template>

<style scoped>
.clip-toggle {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-sm);
}

.polygon-panel {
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

.row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.count {
  color: var(--color-text-muted);
}

.options {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

fieldset {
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

.modes {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.mode {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  cursor: pointer;
}

.mode input {
  margin-top: 0.25rem;
  accent-color: var(--color-accent);
}

.mode span {
  display: flex;
  flex-direction: column;
  font-size: var(--text-sm);
}

.height {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.limit {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-sm);
}

.range {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: var(--space-2);
}

.range input {
  width: 100%;
  min-width: 0;
}

.range label {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: var(--space-1);
  color: var(--color-text-muted);
  font-size: var(--text-sm);
}
</style>
