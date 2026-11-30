<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'

import { CropOverlay, type CropBounds } from '@/features/crop'
import { MeasureOverlay, type Vec3 } from '@/features/measure'
import ErrorState from '@/shared/ErrorState.vue'

import type { ColorMode, PointAttributeInfo } from './colorModes'
import { mountPotreeViewer, type PotreeViewerHandle } from './potreeViewer'

const props = withDefaults(
  defineProps<{
    url: string
    pointSize: number
    colorMode: ColorMode
    measuring?: boolean
    /** Pick points for another tool (Crop); the page decides who gets each pick. */
    picking?: boolean
    cropBounds?: CropBounds | null
    cropCorners?: Vec3[]
    measurePoints?: Vec3[]
    measureLabel?: string | null
  }>(),
  {
    measuring: false,
    picking: false,
    cropBounds: null,
    cropCorners: () => [],
    measurePoints: () => [],
    measureLabel: null,
  },
)
const emit = defineEmits<{ pick: [point: Vec3]; loaded: [attributes: PointAttributeInfo[]] }>()

const element = ref<HTMLElement | null>(null)
const error = ref<string | null>(null)
const viewVersion = ref(0)
let handle: PotreeViewerHandle | null = null
let unmounted = false
let stopMeasuring: (() => void) | null = null
let stopUpdates: (() => void) | null = null
let attempt = 0

function project(point: Vec3) {
  return handle?.project(point) ?? { x: NaN, y: NaN, visible: false }
}

// Picking only runs while the tool is on, and markers are only placed again after
// each frame while there is something to draw.
function syncMeasuring(): void {
  stopMeasuring?.()
  stopMeasuring = null
  if (handle && (props.measuring || props.picking))
    stopMeasuring = handle.enableMeasure((point) => emit('pick', point))
}

function syncUpdates(): void {
  stopUpdates?.()
  stopUpdates = null
  if (
    handle &&
    (props.measurePoints.length > 0 || props.cropBounds || props.cropCorners.length > 0)
  ) {
    stopUpdates = handle.onUpdate(() => (viewVersion.value += 1))
  }
}

defineExpose({ resetView: () => handle?.resetView() })

watch(
  () => props.pointSize,
  (size) => handle?.setPointSize(size),
)
watch(
  () => props.colorMode,
  (mode) => handle?.setColorMode(mode),
)
watch(() => props.measuring || props.picking, syncMeasuring)
watch(
  () => props.measurePoints.length > 0 || !!props.cropBounds || props.cropCorners.length > 0,
  syncUpdates,
)

async function load(): Promise<void> {
  const current = ++attempt
  error.value = null
  handle?.dispose()
  handle = null
  try {
    const mounted = await mountPotreeViewer(element.value!, props.url, undefined, (attributes) => {
      if (current === attempt) emit('loaded', attributes)
    })
    if (unmounted || current !== attempt) return mounted.dispose()
    handle = mounted
    handle.setPointSize(props.pointSize)
    handle.setColorMode(props.colorMode)
    syncMeasuring()
    syncUpdates()
  } catch {
    if (current === attempt) error.value = 'The 3D viewer could not be loaded.'
  }
}

onMounted(load)

onBeforeUnmount(() => {
  unmounted = true
  stopMeasuring?.()
  stopUpdates?.()
  handle?.dispose()
})
</script>

<template>
  <div class="viewer-canvas-root">
    <div class="viewer-frame">
      <div ref="element" class="viewer-canvas" />
      <CropOverlay
        :bounds="cropBounds"
        :corners="cropCorners"
        :project="project"
        :version="viewVersion"
      />
      <MeasureOverlay
        :points="measurePoints"
        :project="project"
        :version="viewVersion"
        :label="measureLabel"
      />
    </div>
    <div v-if="error" class="viewer-canvas-error">
      <ErrorState :message="error" retryable @retry="load" />
    </div>
  </div>
</template>

<style scoped>
.viewer-canvas-root {
  position: relative;
  width: 100%;
  height: 100%;
}

.viewer-frame {
  position: absolute;
  inset: 0;
  overflow: hidden;
  background: #000;
}

.viewer-canvas {
  position: absolute;
  inset: 0;
}

.viewer-canvas-error {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  padding: var(--space-4);
}
</style>
