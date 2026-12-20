<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

import ErrorState from '@/shared/ErrorState.vue'

import { fetchClassCounts, type ClassCounts, type ClassVisibility } from './classVisibility'
import type { ColorMode, PointAttributeInfo } from './colorModes'
import { mountPotreeViewer, type PotreeViewerHandle } from './potreeViewer'
import { sceneTheme, type SceneBackground } from './sceneBackground'
import type { CameraState, ViewerSettings } from './viewerSettings'

const props = withDefaults(
  defineProps<{
    url: string
    pointSize: number
    colorMode: ColorMode
    /** Camera and display settings; changes are applied to the running viewer. */
    settings?: Partial<ViewerSettings>
    /** Where the camera starts instead of fitting the view to the cloud. */
    camera?: CameraState | null
    background?: SceneBackground
    /** Classes the view draws; display only. */
    classVisibility?: ClassVisibility | null
  }>(),
  {
    settings: undefined,
    camera: null,
    background: 'gradient',
    classVisibility: null,
  },
)
const emit = defineEmits<{
  loaded: [attributes: PointAttributeInfo[]]
  ready: [handle: PotreeViewerHandle]
  /** The viewer is about to close; camera is where it was looking from. */
  release: [camera: CameraState | null]
  /** Points per class from the octree's histogram, or null when it has none. */
  classCounts: [counts: ClassCounts | null]
}>()

const element = ref<HTMLElement | null>(null)
const error = ref<string | null>(null)
let handle: PotreeViewerHandle | null = null
let unmounted = false
let attempt = 0

const theme = computed(() => sceneTheme(props.background))

defineExpose({ resetView: () => handle?.resetView(), getHandle: () => handle })

watch(
  () => props.pointSize,
  (size) => handle?.setPointSize(size),
)
watch(
  () => props.colorMode,
  (mode) => handle?.setColorMode(mode),
)
watch(
  () => props.settings,
  (settings) => settings && handle?.applySettings(settings),
  { deep: true },
)
watch(
  () => props.background,
  (background) => handle?.setBackground(background),
)
watch(
  () => props.classVisibility,
  (visibility) => visibility && handle?.setClassVisibility(visibility),
  { deep: true },
)
function closeViewer(): void {
  if (!handle) return
  // Only the editor, which passes settings, keeps the camera between viewers.
  if (props.settings) emit('release', handle.getCamera())
  handle.dispose()
  handle = null
}

const LOAD_ERROR = 'The 3D viewer could not be loaded.'

async function load(): Promise<void> {
  const current = ++attempt
  let failed = false
  error.value = null
  closeViewer()
  // The cloud loads after the viewer is mounted; a failure then closes the viewer as well,
  // releasing it so the page drops the handle it was given with `ready`.
  function onLoadError(): void {
    if (current !== attempt || unmounted) return
    failed = true
    closeViewer()
    error.value = LOAD_ERROR
  }
  try {
    const mounted = await mountPotreeViewer(
      element.value!,
      props.url,
      undefined,
      (attributes) => {
        if (current !== attempt) return
        emit('loaded', attributes)
        void fetchClassCounts(props.url).then((counts) => {
          if (current === attempt && !unmounted) emit('classCounts', counts)
        })
      },
      { settings: props.settings, camera: props.camera, onLoadError },
    )
    if (unmounted || current !== attempt || failed) return mounted.dispose()
    handle = mounted
    handle.setPointSize(props.pointSize)
    handle.setColorMode(props.colorMode)
    handle.setBackground(props.background)
    if (props.classVisibility) handle.setClassVisibility(props.classVisibility)
    emit('ready', mounted)
  } catch {
    if (current === attempt) error.value = LOAD_ERROR
  }
}

onMounted(load)

onBeforeUnmount(() => {
  unmounted = true
  closeViewer()
})
</script>

<template>
  <div class="viewer-canvas-root" :class="theme.class" :style="theme.style" @contextmenu.prevent>
    <div class="viewer-frame">
      <div ref="element" class="viewer-canvas" />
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
  /* Seen only where Potree leaves the canvas transparent (the light grey background). */
  background: var(--scene-bg, #000);
}

.viewer-canvas {
  position: absolute;
  inset: 0;
  /* Potree handles every touch gesture; the page must not scroll or zoom under it. */
  touch-action: none;
}

.viewer-canvas-error {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  padding: var(--space-4);
}
</style>
