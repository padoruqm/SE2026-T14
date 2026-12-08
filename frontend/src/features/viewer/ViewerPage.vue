<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { RouterLink } from 'vue-router'

import {
  CropOverlay,
  CropPanel,
  CropRequest,
  useCropRequest,
  useCropSelection,
  type CropBounds,
  type CropOutputFormat,
} from '@/features/crop'
import type { Vec3 } from '@/features/measure'
import PerfOverlay from '@/features/editor/PerfOverlay.vue'
import {
  MeasureOverlay,
  MeasurePanel,
  distanceUnit,
  formatLength,
  useMeasure,
} from '@/features/measure'
import AppIcon from '@/shared/AppIcon.vue'
import EmptyState from '@/shared/EmptyState.vue'
import ErrorState from '@/shared/ErrorState.vue'
import LoadingState from '@/shared/LoadingState.vue'
import { apiBaseUrl } from '@/shared/config'
import { NARROW_VIEWPORT, useMediaQuery } from '@/shared/useMediaQuery'

import ClassificationLegend from './ClassificationLegend.vue'
import DownloadPanel from './DownloadPanel.vue'
import MetadataPanel from './MetadataPanel.vue'
import ViewerCanvas from './ViewerCanvas.vue'
import ViewerControls from './ViewerControls.vue'
import ViewerSidePanel, { type SidePanelTab } from './ViewerSidePanel.vue'
import { checkWebGL } from './checkWebGL'
import { allVisible, type ClassCounts, type ClassVisibility } from './classVisibility'
import { DEFAULT_COLOR_RAMP, type ColorRamp } from './colorRamps'
import {
  disabledColorModes,
  selectDefaultColorMode,
  type ColorMode,
  type PointAttributeInfo,
} from './colorModes'
import { LIGHT_POINT_BUDGET, lightBudgetReason, readDevice } from './deviceProfile'
import type { PotreeViewerHandle } from './potreeViewer'
import { useSceneBackground } from './sceneBackground'
import { usePointCloudMetadata } from './usePointCloudMetadata'
import { STANDARD_POINT_BUDGET } from './viewerSettings'

const props = defineProps<{ id: string }>()

const webgl = checkWebGL()
const { state, pointCloud, error, errorKind, reload } = usePointCloudMetadata(() => props.id)

const pointSize = ref(1)
const narrow = useMediaQuery(NARROW_VIEWPORT)
// On narrow screens the panel is a sheet over the canvas, so it starts closed.
const panelOpen = ref(!narrow.value)
watch(narrow, (isNarrow) => (panelOpen.value = !isNarrow))
const panelTab = ref<SidePanelTab>('info')
// Until the cloud has loaded its attributes are unknown, so nothing is disabled yet.
const pointAttributes = ref<PointAttributeInfo[] | null>(null)
const chosenColorMode = ref<ColorMode | null>(null)
const colorMode = computed<ColorMode>({
  get: () =>
    chosenColorMode.value ??
    (pointAttributes.value ? selectDefaultColorMode(pointAttributes.value) : 'elevation'),
  set: (mode) => (chosenColorMode.value = mode),
})
const unavailableColorModes = computed(() =>
  pointAttributes.value ? disabledColorModes(pointAttributes.value) : [],
)
const canvas = useTemplateRef('canvas')
// A touch device reporting 4 GB of memory or less starts on the light budget; where memory
// is not reported the standard one is kept. Either can be changed in the toolbar.
const settings = reactive<{ pointBudget: number; colorRamp: ColorRamp }>({
  pointBudget: lightBudgetReason(readDevice()) ? LIGHT_POINT_BUDGET : STANDARD_POINT_BUDGET,
  colorRamp: DEFAULT_COLOR_RAMP,
})
const { background, set: setBackground } = useSceneBackground()
const classVisibility = ref<ClassVisibility>(allVisible())
const classCounts = ref<ClassCounts | null>(null)
const statsOpen = ref(false)
const handle = shallowRef<PotreeViewerHandle | null>(null)
const { active, points, coordinates, measurement, confirmingClear, ...measure } = useMeasure()
const crs = computed(() => pointCloud.value?.metadata.crs ?? null)
const measureLabel = computed(() =>
  measurement.value && !distanceUnit(crs.value).geographic
    ? formatLength(measurement.value.distance, crs.value)
    : null,
)
const datasetBounds = computed<CropBounds | null>(() => pointCloud.value?.metadata.bounds ?? null)
const crop = useCropSelection(datasetBounds)
// Both tools pick points in the viewer, so only one is on at a time.
const cropOutline = computed(() => crop.bounds.value ?? crop.selection.value)

function toggleMeasure(): void {
  if (active.value) {
    measure.stop()
    return
  }
  crop.stopPicking()
  measure.start()
}

function toggleCropPicking(): void {
  if (crop.picking.value) {
    crop.stopPicking()
    return
  }
  measure.stop()
  crop.startPicking()
}

const cropRequest = useCropRequest(() => props.id)
const toolsInUse = computed<SidePanelTab[]>(() => [
  ...(active.value ? (['measure'] as const) : []),
  ...(crop.picking.value ? (['crop'] as const) : []),
])

// Opening another point cloud (such as a crop result) reuses this page, so the
// region and measurement picked on the previous one must not carry over.
watch(
  () => props.id,
  () => {
    pointAttributes.value = null
    chosenColorMode.value = null
    classVisibility.value = allVisible()
    classCounts.value = null
    measure.reset()
    crop.stopPicking()
    crop.clear()
  },
)

function submitCrop(format: CropOutputFormat): void {
  if (crop.bounds.value) void cropRequest.submit(crop.bounds.value, format)
}

function onPick(point: Vec3): void {
  if (active.value) measure.addPoint(point)
  else crop.addCorner(point)
}

// Measure and crop pick points through the viewer handle; their markers are drawn
// over the canvas and placed again after each frame while there is something to draw.
const viewVersion = ref(0)
let stopPicking: (() => void) | null = null
let stopUpdates: (() => void) | null = null

function project(point: Vec3) {
  return handle.value?.project(point) ?? { x: NaN, y: NaN, visible: false }
}

function syncPicking(): void {
  stopPicking?.()
  stopPicking = null
  if (handle.value && (active.value || crop.picking.value))
    stopPicking = handle.value.enableMeasure(onPick)
}

function syncUpdates(): void {
  stopUpdates?.()
  stopUpdates = null
  if (handle.value && (points.value.length > 0 || cropOutline.value || crop.corners.value.length))
    stopUpdates = handle.value.onUpdate(() => (viewVersion.value += 1))
}

function onReady(ready: PotreeViewerHandle): void {
  handle.value = ready
  syncPicking()
  syncUpdates()
}

function onRelease(): void {
  stopPicking?.()
  stopUpdates?.()
  stopPicking = stopUpdates = null
  handle.value = null
}

watch(() => active.value || crop.picking.value, syncPicking)
watch(
  () => points.value.length > 0 || !!cropOutline.value || crop.corners.value.length > 0,
  syncUpdates,
)
onBeforeUnmount(onRelease)
const url = computed(() => `${apiBaseUrl}/api/pointcloud/${props.id}/viewer/metadata.json`)
const notFound = computed(() => state.value === 'error' && errorKind.value === 'notFound')
const conversionFailed = computed(() => pointCloud.value?.status === 'failed')
const unavailable = computed(
  () => !webgl || state.value === 'loading' || state.value === 'error' || conversionFailed.value,
)
</script>

<template>
  <section class="viewer-page">
    <div v-if="unavailable" class="viewer-state">
      <h1 class="sr-only">Viewer</h1>
      <p class="viewer-state-id muted">{{ id }}</p>

      <ErrorState
        v-if="!webgl"
        title="3D view is not available"
        message="Your browser could not start WebGL, which the viewer needs. Turn on hardware acceleration or try another browser, such as a current version of Chrome, Edge or Firefox."
      >
        <RouterLink to="/upload">Back to upload</RouterLink>
      </ErrorState>

      <LoadingState v-else-if="state === 'loading'" label="Loading point cloud…" />

      <ErrorState
        v-else-if="notFound"
        title="Point cloud not found"
        message="This point cloud does not exist or was removed."
      >
        <RouterLink to="/upload">Back to upload</RouterLink>
      </ErrorState>

      <ErrorState v-else-if="state === 'error'" :message="error ?? ''" retryable @retry="reload">
        <RouterLink to="/upload">Back to upload</RouterLink>
      </ErrorState>

      <ErrorState
        v-else
        title="Processing failed"
        message="This point cloud could not be prepared for viewing. Upload the file again."
      >
        <RouterLink to="/upload">Back to upload</RouterLink>
      </ErrorState>
    </div>

    <template v-else>
      <div class="viewer-toolbar">
        <div class="viewer-title">
          <h1 :title="pointCloud?.filename">{{ pointCloud?.filename ?? 'Viewer' }}</h1>
          <span class="viewer-id muted">{{ id }}</span>
        </div>
        <ViewerControls
          v-model:point-size="pointSize"
          v-model:color-mode="colorMode"
          v-model:point-budget="settings.pointBudget"
          v-model:color-ramp="settings.colorRamp"
          :background="background"
          :stats-open="statsOpen"
          :disabled-color-modes="unavailableColorModes"
          @update:background="setBackground"
          @toggle-stats="statsOpen = !statsOpen"
          @reset-view="canvas?.resetView()"
        />
        <button
          type="button"
          class="panel-toggle"
          aria-label="Side panel"
          aria-controls="side-panel"
          :aria-expanded="panelOpen"
          @click="panelOpen = !panelOpen"
        >
          <AppIcon name="panel" />
          Panel
        </button>
      </div>

      <div class="viewer-body">
        <div class="viewer-stage">
          <ViewerCanvas
            :key="url"
            ref="canvas"
            :url="url"
            :point-size="pointSize"
            :color-mode="colorMode"
            :settings="settings"
            :background="background"
            :class-visibility="classVisibility"
            @ready="onReady"
            @release="onRelease"
            @loaded="pointAttributes = $event"
            @class-counts="classCounts = $event"
          />
          <CropOverlay
            :bounds="cropOutline"
            :corners="crop.corners.value"
            :project="project"
            :version="viewVersion"
          />
          <MeasureOverlay
            :points="points"
            :project="project"
            :version="viewVersion"
            :label="measureLabel"
          />
          <div v-if="state === 'empty'" class="viewer-notice">
            <EmptyState
              title="No details yet"
              message="The file has no readable header information, but you can still try to view it."
            />
          </div>
          <div v-if="colorMode === 'classification'" class="viewer-legend">
            <ClassificationLegend v-model:visibility="classVisibility" :counts="classCounts" />
          </div>
          <div v-if="statsOpen" class="viewer-stats">
            <PerfOverlay :handle="handle" @close="statsOpen = false" />
          </div>
        </div>

        <ViewerSidePanel
          id="side-panel"
          v-model:tab="panelTab"
          :in-use="toolsInUse"
          :hidden="!panelOpen"
        >
          <template #info>
            <MetadataPanel :id="id" />
          </template>
          <template #measure>
            <MeasurePanel
              :active="active"
              :coordinates="coordinates"
              :measurement="measurement"
              :confirming-clear="confirmingClear"
              :crs="crs"
              @toggle="toggleMeasure"
              @request-clear="measure.requestClear"
              @confirm-clear="measure.confirmClear"
              @cancel-clear="measure.cancelClear"
            />
          </template>
          <template #crop>
            <CropPanel
              :picking="crop.picking.value"
              :corner-count="crop.corners.value.length"
              :selection="crop.selection.value"
              :bounds="crop.bounds.value"
              :error="crop.error.value"
              :crs="crs"
              @toggle-picking="toggleCropPicking"
              @change="crop.setBounds"
              @clear="crop.clear"
            />
            <CropRequest
              :bounds="crop.bounds.value"
              :state="cropRequest.state.value"
              :progress="cropRequest.progress.value"
              :result-id="cropRequest.resultId.value"
              :error="cropRequest.error.value"
              :retryable="cropRequest.retryable.value"
              @submit="submitCrop"
              @retry="cropRequest.retry"
            />
          </template>
          <template #download>
            <DownloadPanel
              v-if="pointCloud"
              :id="id"
              :filename="pointCloud.filename"
              :ready="pointCloud.status === 'ready'"
            />
          </template>
        </ViewerSidePanel>
      </div>
    </template>
  </section>
</template>

<style scoped>
.viewer-page {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.viewer-state {
  padding: var(--space-5) var(--space-4);
}

.viewer-state-id {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  text-align: center;
}

.viewer-toolbar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2) var(--space-5);
  min-height: var(--toolbar-h);
  padding: var(--space-2) var(--space-4);
  border-bottom: 1px solid var(--color-border);
  background: var(--color-surface);
}

.viewer-title {
  display: flex;
  flex: 1 1 12rem;
  align-items: baseline;
  gap: var(--space-3);
  min-width: 0;
}

.viewer-title h1 {
  min-width: 0;
  overflow: hidden;
  font-size: var(--text-lg);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.viewer-id {
  flex: none;
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}

.panel-toggle[aria-expanded='true'] {
  border-color: var(--color-accent);
  color: var(--color-accent);
}

.viewer-body {
  position: relative;
  display: flex;
  flex: 1;
  min-height: 0;
}

.viewer-stage {
  position: relative;
  flex: 1;
  min-width: 0;
}

.viewer-notice {
  position: absolute;
  top: var(--space-3);
  right: var(--space-3);
  left: var(--space-3);
  z-index: 2;
}

.viewer-legend {
  position: absolute;
  bottom: var(--space-3);
  left: var(--space-3);
  z-index: 2;
}

.viewer-stats {
  position: absolute;
  top: var(--space-3);
  right: var(--space-3);
  z-index: 2;
}

@media (max-width: 899px) {
  .viewer-toolbar {
    gap: var(--space-2) var(--space-3);
    padding: var(--space-2) var(--space-3);
  }

  .viewer-id {
    display: none;
  }

  /* Title and panel button share the first row, the controls get the second. */
  .viewer-title {
    flex-basis: 0;
  }

  .panel-toggle {
    order: 2;
  }

  .viewer-toolbar :deep(.viewer-controls) {
    flex-basis: 100%;
    order: 3;
  }

  .viewer-legend {
    top: var(--space-3);
    bottom: auto;
  }
}
</style>
