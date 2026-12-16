<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, useTemplateRef, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'

import { useAnnotations } from '@/features/annotations/useAnnotations'
import SceneAnnotationPanel from '@/features/annotations/SceneAnnotationPanel.vue'
import SceneAnnotations from '@/features/annotations/SceneAnnotations.vue'
import { placeAnnotations, type SceneSite } from '@/features/annotations/scene'
import { useSceneAnnotate } from '@/features/annotations/useSceneAnnotate'
import { useAuth } from '@/features/auth/useAuth'
import { MeasureScene, MeasureToolPanel, useMeasureTool } from '@/features/measure'
import { getProject, type Project } from '@/features/projects/api'
import { editingProject } from '@/features/projects/editing'
import { downloadHref, getExport, type ExportRecord } from '@/features/exports/api'
import { formatClassList } from '@/features/editor-tools/recipe'
import { showOnly, type ClassVisibility } from '@/features/viewer/classVisibility'
import LockBanner from '@/features/projects/LockBanner.vue'
import { useProjectLock } from '@/features/projects/useProjectLock'
import { colorRamp, nextColorRamp } from '@/features/viewer/colorRamps'
import { formatPointCount } from '@/features/viewer/formatMetadata'
import ViewerCanvas from '@/features/viewer/ViewerCanvas.vue'
import ClassificationLegend from '@/features/viewer/ClassificationLegend.vue'
import { checkWebGL } from '@/features/viewer/checkWebGL'
import {
  allVisible,
  hiddenCount,
  isAllVisible,
  presentClasses,
  type ClassCounts,
} from '@/features/viewer/classVisibility'
import { backgroundOption, sceneTheme, useSceneBackground } from '@/features/viewer/sceneBackground'
import {
  COLOR_MODE_OPTIONS,
  disabledColorModes,
  selectDefaultColorMode,
  type ColorMode,
  type PointAttributeInfo,
} from '@/features/viewer/colorModes'
import type { PotreeViewerHandle } from '@/features/viewer/potreeViewer'
import {
  POINT_SIZE_RANGE,
  pointBudgetLabel,
  stepPointBudget,
  type CameraPreset,
  type CameraState,
  type ViewerSettings,
} from '@/features/viewer/viewerSettings'
import AppIcon from '@/shared/AppIcon.vue'
import ErrorState from '@/shared/ErrorState.vue'
import LoadingState from '@/shared/LoadingState.vue'
import { apiBaseUrl } from '@/shared/config'
import PanelResizeHandle from '@/shared/PanelResizeHandle.vue'
import { NARROW_VIEWPORT, useMediaQuery } from '@/shared/useMediaQuery'
import { useResizablePanel } from '@/shared/useResizablePanel'

import { describeBuildFailure } from '@/shared/apiErrors'

import type { ExportFormat, Site, SizeEstimate } from './api'
import DisplayPanel from './DisplayPanel.vue'
import ExportDialog from './ExportDialog.vue'
import EditorSidePanel, { EDITOR_TABS, type EditorTab } from './EditorSidePanel.vue'
import HotkeyCheatSheet from './HotkeyCheatSheet.vue'
import InfoPanel from './InfoPanel.vue'
import PerfOverlay from './PerfOverlay.vue'
import ShowClassesPanel from './ShowClassesPanel.vue'
import StatusChip from './StatusChip.vue'
import SiteBoxOverlay from './SiteBoxOverlay.vue'
import NoteBox from '@/features/people/NoteBox.vue'
import { ago, doing, editingIn, usePeople } from '@/features/people/usePresence'
import { getSiteEstimate, setSiteNote } from './api'
import { tabHold, useTabHold } from './tabLock'
import { bindPointSizeWheel, useHotkeys, type EditorActions, type Hotkey } from './hotkeys'
import { autoBudgetReason, useSiteViews } from './siteViews'
import { useSiteBuild } from './useSiteBuild'
import { useSiteExport } from './useSiteExport'
import { useSites } from './useSites'
import CameraPanel from './CameraPanel.vue'
import CutPanel from '@/features/editor-tools/CutPanel.vue'
import FilterPanel from '@/features/editor-tools/FilterPanel.vue'
import PolygonPanel from '@/features/editor-tools/PolygonPanel.vue'
import RecipePanel from '@/features/editor-tools/RecipePanel.vue'
import { useRecipe } from '@/features/editor-tools/useRecipe'
import { overlapIsClass12 } from '@/features/editor-tools/classFilterBridge'
import { useShownClassesStep } from '@/features/editor-tools/useShownClassesStep'

const props = defineProps<{ id: string; siteId: string }>()

const webgl = checkWebGL()
const auth = useAuth()
// Editing needs Edit (here or on the map); just opening a site never takes the lock.
const editing = computed(() => auth.isEditor.value && editingProject.value === props.id)
const lock = useProjectLock(() => (editing.value ? props.id : ''), {
  readonly: () => !editing.value,
})
const readonly = computed(() => !editing.value || lock.state.value !== 'held')
const notEditingReason = computed(() =>
  !editing.value ? 'Press Edit to change this site' : 'Waiting for the editing lock',
)
function toggleEdit(): void {
  editingProject.value = editing.value ? null : props.id
}
const mapHref = computed(() => ({
  path: '/',
  query: { project: props.id, focus: `site:${props.siteId}` },
}))

// `?focus=annotation:<id>` flies to an annotation; `?focus=export:<id>` shows what an export
// kept (its classes) and says that the site may have changed since.
const route = useRoute()
const focusExport = ref<ExportRecord | null>(null)

const { state: sitesState, sites, error: sitesError, reload, replace } = useSites(() => props.id)
const site = computed(() => sites.value.find((item) => item.id === props.siteId) ?? null)

const project = ref<Project | null>(null)
watch(
  () => props.id,
  (id) => {
    project.value = null
    getProject(id)
      .then((loaded) => id === props.id && (project.value = loaded))
      .catch(() => {})
  },
  { immediate: true },
)
const layerLabel = computed(() => {
  const layerId = site.value?.layerId
  return project.value?.layers?.find((layer) => layer.id === layerId)?.label ?? null
})
// The dataset, the recipe and the measurements are in the site's CRS (its survey layer's).
const crs = computed(() => site.value?.crs ?? project.value?.crs ?? null)

const views = useSiteViews()
const view = computed(() => views.get(props.siteId))

const builds = useSiteBuild({ onFinished: replace })
const build = computed(() => builds.of(props.siteId))
const building = computed(
  () =>
    site.value?.status === 'building' ||
    (build.value.state !== 'idle' && build.value.state !== 'failed'),
)
const buildError = computed(
  () =>
    build.value.error ??
    (site.value?.status === 'failed' ? describeBuildFailure(site.value.error) : null),
)
const failed = computed(
  () => !building.value && (site.value?.status === 'failed' || build.value.state === 'failed'),
)

// A site that is already building when the page opens has no job of ours to follow.
watch(
  () => [site.value?.id, site.value?.status] as const,
  ([id, status]) => {
    if (id && status === 'building') void builds.watchSite(id)
  },
  { immediate: true },
)

// The recipe panels save after a short pause; the build must see the last edit.
const recipeStore = useRecipe(() => props.siteId)

const buildBlocked = ref<string | null>(null)
watch(
  () => props.siteId,
  () => (buildBlocked.value = null),
)

async function startBuild(): Promise<void> {
  const current = site.value
  if (!current || readonly.value) return
  buildBlocked.value = null
  if (!(await recipeStore.flush())) {
    buildBlocked.value = `Build not started: ${recipeStore.error.value ?? 'the recipe could not be saved.'}`
    return
  }
  void builds.start(current.id)
}

// How big a build would be: a warning above the soft limit, Build off above the hard one.
const estimate = ref<SizeEstimate | null>(null)
watch(
  () => [props.siteId, site.value?.updatedAt, site.value?.tileIds.join()] as const,
  async ([siteId], _old, onCleanup) => {
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    try {
      const value = await getSiteEstimate(siteId, controller.signal)
      if (siteId === props.siteId) estimate.value = value
    } catch {
      if (!controller.signal.aborted) estimate.value = null
    }
  },
  { immediate: true },
)
const sizeNote = computed(() => {
  const e = estimate.value
  if (!e || e.level === 'ok') return null
  const points = formatPointCount(e.points)
  return e.level === 'over'
    ? {
        level: 'over',
        text: `Too large to build: about ${points} points (the limit is ${formatPointCount(e.maxPoints)}). Draw a smaller site or split it.`,
      }
    : {
        level: 'warn',
        text: `Large site: about ${points} points before its recipe. The build may take several minutes.`,
      }
})

// A saved recipe answers with the whole site (status stale or empty): show it at once.
watch(recipeStore.lastSaved, (saved) => {
  if (saved && saved.id === props.siteId && typeof saved.status === 'string') {
    replace(saved as unknown as Site)
  }
})

const exportsState = useSiteExport()
const exportEntry = computed(() => exportsState.of(props.siteId))
const exportOpen = ref(false)
/** Why Export is off, or null when the site can be exported. */
const exportBlocked = computed<string | null>(() => {
  const current = site.value
  if (!current) return 'Loading the site…'
  if (building.value) return 'The site is building. Export when it is ready.'
  switch (current.status) {
    case 'ready':
      return null
    case 'stale':
      return 'Rebuild first: the recipe changed since the last build.'
    case 'failed':
      return 'The last build failed. Rebuild first.'
    case 'empty':
      return 'Build the site first.'
    default:
      return 'Wait until the build finishes.'
  }
})

function openExport(): void {
  if (exportBlocked.value || readonly.value) return
  exportsState.reset(props.siteId)
  exportOpen.value = true
}

function submitExport(format: ExportFormat, note: string | null): void {
  void exportsState.start(props.siteId, format, note)
}

const buildLabel = computed(() => (site.value?.datasetId || failed.value ? 'Rebuild' : 'Build'))

// One viewer at a time: the canvas is keyed by site and dataset, so another tab, or a
// finished build, replaces it and the old WebGL context goes away with it.
const stage = computed(() => {
  const current = site.value
  // A failed rebuild keeps the previous dataset viewable.
  if (!current || !current.datasetId || current.status === 'building') return null
  const path = current.viewerUrl ?? `/api/pointcloud/${current.datasetId}/viewer/metadata.json`
  return {
    siteId: current.id,
    url: path.startsWith('/') ? `${apiBaseUrl}${path}` : path,
    key: `${current.id}|${path}`,
  }
})
const stages = computed(() => (stage.value ? [stage.value] : []))

const handle = shallowRef<PotreeViewerHandle | null>(null)
const raw = computed(() => handle.value?.raw ?? null)
const pointAttributes = ref<PointAttributeInfo[] | null>(null)
const elevationBounds = ref<[number, number] | null>(null)
const edlSupported = ref(true)
let stopSettingsSync: (() => void) | null = null

const colorMode = computed<ColorMode>(
  () =>
    view.value.colorMode ??
    (pointAttributes.value ? selectDefaultColorMode(pointAttributes.value) : 'elevation'),
)
const unavailableColorModes = computed(() =>
  pointAttributes.value ? disabledColorModes(pointAttributes.value) : [],
)

function onReady(ready: PotreeViewerHandle, siteId: string): void {
  handle.value = ready
  edlSupported.value = ready.supportsEdl()
  stopSettingsSync?.()
  // Fly mode changes the speed with the wheel, so the store follows Potree for that.
  stopSettingsSync = ready.onSettingsChange(() =>
    views.update(siteId, { settings: { moveSpeed: ready.getSettings().moveSpeed } }),
  )
}

function onLoaded(attributes: PointAttributeInfo[]): void {
  pointAttributes.value = attributes
  elevationBounds.value = handle.value?.getElevationBounds() ?? null
}

function onRelease(siteId: string, camera: CameraState | null): void {
  views.saveCamera(siteId, camera)
  stopSettingsSync?.()
  stopSettingsSync = null
  handle.value = null
  pointAttributes.value = null
  elevationBounds.value = null
  classCounts.value = null
}

function changeSettings(patch: Partial<ViewerSettings>): void {
  views.update(props.siteId, { settings: patch })
}

function usePreset(preset: CameraPreset): void {
  handle.value?.setPreset(preset)
}

const measureTool = useMeasureTool()
// 3D view look: background (one for the app), classes shown (per site, display only), tilt.
const sceneBackground = useSceneBackground()
const stageTheme = computed(() => sceneTheme(sceneBackground.background.value))
const classCounts = ref<ClassCounts | null>(null)
const overlapAsClass12 = computed(() =>
  overlapIsClass12((pointAttributes.value ?? []).map((attribute) => attribute.name)),
)
// The Filter tab offers to start from what Show classes shows.
const shownClasses = useShownClassesStep(
  () => props.siteId,
  () => ({
    visibility: view.value.classes,
    counts: classCounts.value,
    overlapAsClass12: overlapAsClass12.value,
  }),
)
const hiddenClassCount = computed(() => {
  const classes = view.value.classes
  if (isAllVisible(classes)) return 0
  const present = presentClasses(classCounts.value)
  return present ? hiddenCount(classes, present) : classes.hidden.length
})
watch(
  () => props.siteId,
  () => measureTool.stop(),
)

const narrow = useMediaQuery(NARROW_VIEWPORT)
const panelOpen = ref(!narrow.value)
const { width: panelWidth, startResize } = useResizablePanel('pce.editor.panelWidth')
watch(narrow, (isNarrow) => (panelOpen.value = !isNarrow))
const panelTab = ref<EditorTab>('info')
const statsOpen = ref(false)
const cheatOpen = ref(false)

// Annotations of the project; the pins show those inside this site (x, y, z in its CRS).
const annotationStore = useAnnotations(() => props.id)
const annotate = useSceneAnnotate(annotationStore)
let focusDone = ''
watch(
  () => [route?.query.focus, annotationStore.loaded.value, props.siteId] as const,
  async ([focus]) => {
    const value = typeof focus === 'string' ? focus : ''
    if (!value || focusDone === value + props.siteId) return
    const [kind, id] = value.split(':')
    if (kind === 'annotation' && id) {
      if (!annotationStore.loaded.value) return
      focusDone = value + props.siteId
      panelTab.value = 'annotate'
      annotationStore.select(id, { focus: true })
    } else if (kind === 'export' && id) {
      focusDone = value + props.siteId
      try {
        const record = await getExport(id)
        if (record.siteId !== props.siteId) return
        focusExport.value = record
        if (record.classesKept)
          views.update(props.siteId, { classes: showOnly(record.classesKept) })
      } catch {
        // The banner is a convenience; the site shows as usual.
      }
    }
  },
  { immediate: true },
)
const sceneSite = computed<SceneSite | null>(() => {
  const current = site.value
  return current
    ? { id: current.id, crs: current.crs, polygonCrs: current.polygonCrs, bounds: current.bounds }
    : null
})
const scene = computed(() =>
  sceneSite.value
    ? placeAnnotations(annotationStore.items.value, sceneSite.value)
    : { placed: [], outside: 0 },
)
const siteNames = computed(() =>
  Object.fromEntries(sites.value.map((item) => [item.id, item.name])),
)
const canAnnotate = computed(() => !readonly.value && !!handle.value)

// One tool owns the clicks of the 3D view (the viewer's picking service): measure, annotate
// or polygon, named after its tab. Claiming displaces the previous owner, which cleans up.
const pickOwner = ref<string | null>(null)
watch(handle, (current, _previous, onCleanup) => {
  pickOwner.value = current?.picking.owner ?? null
  if (!current) return
  const stop = current.picking.onOwnerChange((owner) => (pickOwner.value = owner))
  onCleanup(() => void stop())
})
const toolsInUse = computed<EditorTab[]>(() =>
  pickOwner.value ? [pickOwner.value as EditorTab] : [],
)

useTabHold('measure', () => measureTool.active.value, 'Stop measuring')
useTabHold(
  'annotate',
  () => annotate.adding.value || !!annotate.pending.value,
  () => 'Place or cancel the annotation',
)

// On a narrow screen the sheet closes so the whole cloud can be picked.
watch(annotate.adding, (adding) => {
  if (!adding) return
  panelTab.value = 'annotate'
  if (narrow.value) panelOpen.value = false
})
// A picking tool lives on its tab: leaving the tab ends it and clears its drawing.
watch(panelTab, (tab) => {
  const picking = handle.value?.picking
  if (picking?.owner && picking.owner !== tab) picking.releaseAll()
  if (tab !== 'annotate' && annotate.adding.value) annotate.cancel()
})
watch(
  () => props.siteId,
  () => {
    annotate.cancel()
    annotationStore.select(null)
  },
)

function onRecipeChanged(): void {
  // The site is replaced from the PATCH answer (see recipeStore.lastSaved).
}

// While the Filter tab is open, the 3D view shows what its classes keep (pending or not).
const filterPreview = shallowRef<ClassVisibility | null>(null)
const shownClassVisibility = computed(() =>
  panelTab.value === 'filter' && filterPreview.value ? filterPreview.value : view.value.classes,
)

// Who else is in this project, and whether someone else holds its lock.
const { inProject } = usePeople()
const othersHere = computed(() => inProject(props.id))
const otherEditor = computed(() => {
  for (const person of othersHere.value) {
    const lock = editingIn(person, props.id)
    if (lock) return { username: person.username, since: lock.since }
  }
  return null
})
async function saveSiteNote(note: string): Promise<void> {
  await setSiteNote(props.siteId, note)
  await reload()
}

// View toggles kept per browser: the site's bounding box, the annotation names.
const showBox = ref(localStorage.getItem('pce.3d.siteBox') === '1')
const annotationLabels = ref(localStorage.getItem('pce.3d.annotationLabels') !== '0')
const annotationsShown = ref(localStorage.getItem('pce.3d.annotations') !== '0')
watch(annotationsShown, (on) => localStorage.setItem('pce.3d.annotations', on ? '1' : '0'))
watch(showBox, (on) => localStorage.setItem('pce.3d.siteBox', on ? '1' : '0'))
watch(annotationLabels, (on) => localStorage.setItem('pce.3d.annotationLabels', on ? '1' : '0'))

const actions: EditorActions = {
  toggleSiteBox: () => (showBox.value = !showBox.value),
  toggleAnnotationLabels: () => (annotationLabels.value = !annotationLabels.value),
  toggleAnnotations: () => (annotationsShown.value = !annotationsShown.value),
  cycleColorMode() {
    if (!handle.value) return
    const usable = COLOR_MODE_OPTIONS.map((option) => option.value).filter(
      (mode) => !unavailableColorModes.value.includes(mode),
    )
    const next = usable[(usable.indexOf(colorMode.value) + 1) % usable.length]
    if (next) views.update(props.siteId, { colorMode: next })
  },
  stepTab(direction) {
    if (tabHold()) return
    panelOpen.value = true
    const ids = EDITOR_TABS.map((item) => item.id)
    const index = ids.indexOf(panelTab.value)
    panelTab.value = ids[(index + direction + ids.length) % ids.length]!
  },
  toggleFly: () =>
    changeSettings({ controls: view.value.settings.controls === 'fly' ? 'orbit' : 'fly' }),
  isFlying: () => view.value.settings.controls === 'fly',
  toggleProjection: () =>
    changeSettings({
      projection:
        view.value.settings.projection === 'orthographic' ? 'perspective' : 'orthographic',
    }),
  resetView: () => usePreset('reset'),
  setPreset: usePreset,
  toggleEdl() {
    if (!handle.value || !edlSupported.value) return
    const { edl } = view.value.settings
    changeSettings({ edl: { ...edl, enabled: !edl.enabled } })
  },
  toggleStats: () => (statsOpen.value = !statsOpen.value),
  toggleCheatSheet: () => (cheatOpen.value = !cheatOpen.value),
  stepPointSize(direction) {
    const { min, max, step } = POINT_SIZE_RANGE
    const next = Math.min(max, Math.max(min, view.value.pointSize + direction * step))
    views.update(props.siteId, { pointSize: next })
    // Alt + scroll changes it too: say where it is now.
    showFeedback(`Point size ${next}`)
  },
  stepPointBudget(direction) {
    changeSettings({ pointBudget: stepPointBudget(view.value.settings.pointBudget, direction) })
  },
  toggleAnnotate() {
    if (!canAnnotate.value) return
    if (annotate.adding.value) annotate.cancel()
    else annotate.start()
  },
  canAnnotate: () => canAnnotate.value,
  cycleBackground: () => sceneBackground.cycle(),
  cycleColorRamp() {
    changeSettings({ colorRamp: nextColorRamp(view.value.settings.colorRamp) })
    // The ramp colours Elevation: show it.
    if (colorMode.value !== 'elevation') views.update(props.siteId, { colorMode: 'elevation' })
  },
}
// What the last hotkey did, shown briefly at the bottom of the 3D view.
const feedback = ref<{ text: string; key: number } | null>(null)
let feedbackTimer: ReturnType<typeof setTimeout> | undefined
function showFeedback(text: string): void {
  feedback.value = { text, key: (feedback.value?.key ?? 0) + 1 }
  clearTimeout(feedbackTimer)
  feedbackTimer = setTimeout(() => (feedback.value = null), 1600)
}
onBeforeUnmount(() => clearTimeout(feedbackTimer))
const onOff = (on: boolean) => (on ? 'on' : 'off')
function describeHotkey(hotkey: Hotkey): string | null {
  const settings = view.value.settings
  switch (hotkey.id) {
    case 'cheat-sheet':
      return null
    case 'color-mode':
      return `Colour: ${COLOR_MODE_OPTIONS.find((o) => o.value === colorMode.value)?.label ?? colorMode.value}`
    case 'site-box':
      return `Site box ${onOff(showBox.value)}`
    case 'annotation-labels':
      return `Annotation names ${onOff(annotationLabels.value)}`
    case 'annotations':
      return `Annotations ${onOff(annotationsShown.value)}`
    case 'tab-previous':
    case 'tab-next':
      return `Panel: ${EDITOR_TABS.find((tab) => tab.id === panelTab.value)?.label ?? panelTab.value}`
    case 'toggle-fly':
      return settings.controls === 'fly' ? 'Camera: fly' : 'Camera: orbit'
    case 'toggle-projection':
      return settings.projection === 'orthographic' ? 'Orthographic' : 'Perspective'
    case 'budget-down':
    case 'budget-up':
      return `Point budget: ${pointBudgetLabel(settings.pointBudget)}`
    case 'toggle-edl':
      return edlSupported.value
        ? `Eye-dome lighting ${onOff(settings.edl.enabled)}`
        : 'Eye-dome lighting is not available'
    case 'color-ramp':
      return `Elevation colours: ${colorRamp(view.value.settings.colorRamp).label}`
    case 'cycle-background':
      return `Background: ${backgroundOption(sceneBackground.background.value).label}`
    case 'annotate':
      return annotate.adding.value ? 'Annotate: click a point' : 'Annotate off'
    case 'toggle-stats':
      return `FPS and memory ${onOff(statsOpen.value)}`
    default:
      return hotkey.label
  }
}
useHotkeys(actions, {
  onRun: (hotkey) =>
    void nextTick(() => {
      const text = describeHotkey(hotkey)
      if (text) showFeedback(text)
    }),
})

const stageElement = useTemplateRef<HTMLElement>('stageElement')
let unbindWheel: (() => void) | null = null
watch(stageElement, (element) => {
  unbindWheel?.()
  unbindWheel = element ? bindPointSizeWheel(element, actions) : null
})
onBeforeUnmount(() => unbindWheel?.())

const unavailableMessage = computed(() => {
  const current = site.value
  if (!current || current.datasetId) return null
  return failed.value ? 'failed' : 'empty'
})
</script>

<template>
  <section class="editor-page">
    <div v-if="sitesState === 'loading' && sites.length === 0" class="editor-state">
      <h1 class="sr-only">Site editor</h1>
      <LoadingState label="Loading sites…" />
    </div>

    <div v-else-if="sitesState === 'error' && sites.length === 0" class="editor-state">
      <h1 class="sr-only">Site editor</h1>
      <ErrorState :message="sitesError ?? ''" retryable @retry="reload">
        <RouterLink class="button-link" :to="{ path: '/', query: { project: id } }">
          <AppIcon name="map" /> Back to the map
        </RouterLink>
      </ErrorState>
    </div>

    <div v-else-if="!site" class="editor-state">
      <h1 class="sr-only">Site editor</h1>
      <ErrorState
        :title="sites.length === 0 ? 'No sites yet' : 'Site not found'"
        :message="
          sites.length === 0
            ? 'Draw a site on the map to start editing.'
            : 'This site does not exist or was removed.'
        "
      >
        <RouterLink class="button-link" :to="{ path: '/', query: { project: id } }">
          <AppIcon name="map" /> Back to the map
        </RouterLink>
      </ErrorState>
    </div>

    <template v-else>
      <div class="editor-body">
        <div
          ref="stageElement"
          class="editor-stage"
          :class="[
            stageTheme.class,
            { 'hide-ann-labels': !annotationLabels, 'hide-annotations': !annotationsShown },
          ]"
          :style="stageTheme.style"
          @contextmenu.prevent
        >
          <ErrorState
            v-if="!webgl"
            title="3D view is not available"
            message="Your browser could not start WebGL, which the editor needs. Turn on hardware acceleration or try another browser."
          />

          <div v-else-if="building" class="stage-message" data-state="building">
            <h2>Building {{ site.name }}</h2>
            <p class="muted">
              {{
                build.state === 'queued'
                  ? 'Waiting in the queue…'
                  : 'Cutting the tiles and preparing the 3D view. This can take a few minutes.'
              }}
            </p>
            <progress aria-label="Build progress" max="100" :value="build.progress ?? undefined" />
            <p v-if="build.progress !== null" class="muted">{{ Math.round(build.progress) }}%</p>
          </div>

          <div
            v-else-if="unavailableMessage"
            class="stage-message"
            :data-state="unavailableMessage"
          >
            <template v-if="unavailableMessage === 'failed'">
              <h2>Build failed</h2>
              <p class="error-text" role="alert">{{ buildError }}</p>
              <p v-if="readonly" class="muted">An editor has to rebuild this site.</p>
            </template>
            <template v-else>
              <h2>No 3D data yet</h2>
              <p class="muted">
                {{
                  !auth.isEditor.value
                    ? 'An editor has not built this site yet.'
                    : readonly
                      ? 'This site has not been built. Press Edit, then Build: building cuts the tiles to the site and prepares the 3D view.'
                      : 'This site has not been built. Building cuts the tiles to the site and prepares the 3D view.'
                }}
              </p>
            </template>
            <button
              v-if="!readonly"
              type="button"
              class="primary"
              :disabled="estimate?.level === 'over'"
              @click="startBuild"
            >
              {{ buildLabel }}
            </button>
            <p v-if="sizeNote" class="size-note" :class="sizeNote.level" data-testid="size-note">
              {{ sizeNote.text }}
            </p>
          </div>

          <template v-else>
            <ViewerCanvas
              v-for="entry in stages"
              :key="entry.key"
              :url="entry.url"
              :point-size="view.pointSize"
              :color-mode="colorMode"
              :settings="view.settings"
              :camera="view.camera"
              :background="sceneBackground.background.value"
              :class-visibility="shownClassVisibility"
              @ready="onReady($event, entry.siteId)"
              @loaded="onLoaded"
              @release="onRelease(entry.siteId, $event)"
              @class-counts="classCounts = $event"
            />
            <MeasureScene :tool="measureTool" :handle="handle" :crs="crs" />
            <SiteBoxOverlay v-if="showBox && handle" :handle="handle" />
            <Transition name="feedback">
              <p
                v-if="feedback"
                :key="feedback.key"
                class="hotkey-feedback"
                role="status"
                data-testid="hotkey-feedback"
              >
                {{ feedback.text }}
              </p>
            </Transition>
            <div v-if="handle" class="stage-legend">
              <p
                v-if="panelTab === 'filter' && filterPreview"
                class="classes-chip filter-preview"
                role="status"
              >
                Filter preview: only the classes the filter keeps are shown
              </p>
              <ClassificationLegend
                v-if="colorMode === 'classification'"
                :visibility="shownClassVisibility"
                :counts="classCounts"
                @update:visibility="views.update(siteId, { classes: $event })"
              />
              <p v-else-if="hiddenClassCount > 0" class="classes-chip" role="status">
                {{ hiddenClassCount }} {{ hiddenClassCount === 1 ? 'class' : 'classes' }} hidden
                <button type="button" @click="views.update(siteId, { classes: allVisible() })">
                  Show all
                </button>
              </p>
            </div>
            <div v-if="statsOpen" class="stage-overlay">
              <PerfOverlay :handle="handle" @close="statsOpen = false" />
            </div>
            <SceneAnnotations
              v-if="sceneSite"
              :store="annotationStore"
              :annotate="annotate"
              :handle="handle"
              :site="sceneSite"
              :placements="scene.placed"
              :readonly="readonly"
              :site-names="siteNames"
            />
            <HotkeyCheatSheet v-if="cheatOpen" @close="cheatOpen = false" />
          </template>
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

        <aside
          id="side-panel"
          class="editor-aside"
          :class="{ closed: !panelOpen }"
          :style="narrow ? undefined : { width: `${panelWidth}px` }"
        >
          <PanelResizeHandle v-if="!narrow" @start="startResize" />
          <LockBanner
            v-if="lock.state.value === 'lost'"
            :state="lock.state.value"
            :held-by="lock.heldBy.value"
            @retry="lock.acquire()"
          />
          <div v-if="focusExport" class="export-banner" role="status" data-testid="export-banner">
            <span>
              Export <strong>{{ focusExport.filename }}</strong> ({{
                new Date(focusExport.createdAt).toLocaleString()
              }}): classes
              {{
                focusExport.classesKept
                  ? formatClassList(focusExport.classesKept) || 'none'
                  : 'all'
              }}. This is the site as it is now; it may have changed since the export.
            </span>
            <a class="button-link small" :href="downloadHref(focusExport)" download>Download</a>
            <button type="button" class="ghost small" @click="focusExport = null">Dismiss</button>
          </div>

          <header class="aside-head">
            <RouterLink class="button-link back" :to="mapHref" title="This site on the map">
              <AppIcon name="map" /> Back to the map
            </RouterLink>
            <div class="aside-title">
              <h1 :title="site.name">{{ site.name }}</h1>
              <StatusChip :status="site.status" />
            </div>
            <p v-if="project" class="muted project-name">{{ project.name }}</p>
            <div v-if="othersHere.length" class="here-now">
              <span class="muted">Here now:</span>
              <span
                v-for="person in othersHere"
                :key="person.username"
                class="here-person"
                :class="{ editing: !!editingIn(person, props.id) }"
                :title="doing(person)"
              >
                {{ person.username }}
                <small>{{
                  editingIn(person, props.id)
                    ? 'editing'
                    : person.place?.siteId === siteId
                      ? 'this site'
                      : person.role
                }}</small>
              </span>
            </div>
            <p v-if="otherEditor && !editing" class="other-editing" role="status">
              <strong>{{ otherEditor.username }}</strong> is editing this project ({{
                ago(otherEditor.since)
              }}). Their changes show after they rebuild; wait for Done editing before changing
              anything.
            </p>
            <nav v-if="sites.length > 1" class="site-list" aria-label="Sites of this project">
              <RouterLink
                v-for="item in sites"
                :key="item.id"
                :to="`/projects/${encodeURIComponent(id)}/sites/${encodeURIComponent(item.id)}`"
                class="site-link"
                :aria-current="item.id === siteId ? 'page' : undefined"
              >
                <span class="site-name">{{ item.name }}</span>
                <StatusChip :status="item.status" />
              </RouterLink>
            </nav>
            <div class="aside-actions">
              <span v-if="!auth.isEditor.value" class="readonly-badge" data-testid="readonly-badge">
                <AppIcon name="eye" :size="14" />
                Viewer
              </span>
              <button
                v-if="auth.isEditor.value"
                type="button"
                data-testid="edit-project"
                :class="editing ? 'editing' : 'primary'"
                :aria-pressed="editing"
                @click="toggleEdit"
              >
                <AppIcon :name="editing ? 'check' : 'pencil'" />
                {{ editing ? 'Done editing' : 'Edit' }}
              </button>
              <button
                v-if="auth.isEditor.value && site.datasetId && !building"
                type="button"
                :class="{ primary: !readonly && site.status !== 'ready' }"
                :disabled="readonly || estimate?.level === 'over'"
                :title="
                  readonly
                    ? notEditingReason
                    : (sizeNote?.text ?? 'Rebuild the site from its tiles and recipe')
                "
                @click="startBuild"
              >
                <AppIcon name="reset" />
                Rebuild
              </button>
              <button
                v-if="auth.isEditor.value"
                type="button"
                data-testid="export-site"
                :class="{ primary: !readonly && !exportBlocked }"
                :disabled="readonly || !!exportBlocked"
                :title="
                  readonly
                    ? notEditingReason
                    : (exportBlocked ?? 'Export this site as a LAZ or LAS file')
                "
                :aria-describedby="exportBlocked ? 'export-blocked' : undefined"
                @click="openExport"
              >
                <AppIcon name="export" />
                Export
              </button>
              <span v-if="!readonly && exportBlocked" id="export-blocked" class="sr-only">
                {{ exportBlocked }}
              </span>
              <button
                type="button"
                class="background-toggle"
                data-testid="background-toggle"
                :aria-label="`Background: ${backgroundOption(sceneBackground.background.value).label}. Change (B)`"
                :title="`Background: ${backgroundOption(sceneBackground.background.value).label} (B)`"
                @click="actions.cycleBackground()"
              >
                <span
                  class="bg-dot"
                  :class="sceneBackground.background.value"
                  :style="{ background: backgroundOption(sceneBackground.background.value).swatch }"
                  aria-hidden="true"
                />
                <span class="bg-label">Background</span>
              </button>
              <button
                type="button"
                :aria-pressed="showBox"
                title="Site bounding box (X)"
                @click="actions.toggleSiteBox()"
              >
                <AppIcon name="bbox" /> Box
              </button>
              <button
                type="button"
                :aria-pressed="annotationsShown"
                title="Annotations (H)"
                @click="actions.toggleAnnotations()"
              >
                <AppIcon name="pin" /> Pins
              </button>
              <button
                type="button"
                :aria-pressed="annotationLabels"
                :disabled="!annotationsShown"
                title="Annotation names (L)"
                @click="actions.toggleAnnotationLabels()"
              >
                <AppIcon name="tag" /> Names
              </button>
              <button
                type="button"
                :aria-pressed="statsOpen"
                aria-label="FPS and memory"
                title="FPS and memory (P)"
                @click="actions.toggleStats()"
              >
                <AppIcon name="fps" /> FPS
              </button>
              <button
                type="button"
                aria-label="Hotkeys"
                title="Hotkeys (?)"
                @click="actions.toggleCheatSheet()"
              >
                <AppIcon name="help" /> Keys
              </button>
            </div>
            <p v-if="buildBlocked" class="error-text" role="alert" data-testid="build-blocked">
              {{ buildBlocked }}
            </p>
            <p
              v-if="sizeNote && auth.isEditor.value && site.datasetId"
              class="size-note"
              :class="sizeNote.level"
            >
              {{ sizeNote.text }}
            </p>
          </header>
          <div v-if="site.status === 'stale' && !building" role="status" class="stale-banner">
            <AppIcon name="alert" :size="16" />
            <p>
              <strong>Recipe changed:</strong> the 3D view still shows the last build.<template
                v-if="!readonly"
              >
                Rebuild to apply it (export is off until then).</template
              >
            </p>
            <button v-if="!readonly" type="button" class="primary" @click="startBuild">
              Rebuild
            </button>
          </div>
          <div
            v-else-if="failed && site.datasetId"
            role="alert"
            class="stale-banner failed-banner"
            data-testid="failed-banner"
          >
            <AppIcon name="alert" :size="16" />
            <p>
              <strong>Build failed:</strong> {{ buildError }}
              <span class="muted">The 3D view shows the previous build.</span>
            </p>
            <button v-if="!readonly" type="button" class="primary" @click="startBuild">
              Rebuild
            </button>
          </div>

          <EditorSidePanel v-model:tab="panelTab" class="aside-tabs" :in-use="toolsInUse">
            <template #info>
              <NoteBox
                class="site-note"
                :note="site.note"
                :can-edit="!readonly"
                :editor="auth.isEditor.value"
                :save="saveSiteNote"
              />
              <InfoPanel :site="site" :layer-label="layerLabel" :estimate="estimate" />
            </template>
            <template #camera>
              <CameraPanel
                :controls="view.settings.controls"
                :move-speed="view.settings.moveSpeed"
                :projection="view.settings.projection"
                :fov="view.settings.fov"
                :disabled="!handle"
                @change="changeSettings"
                @preset="usePreset"
              />
            </template>
            <template #display>
              <DisplayPanel
                :color-mode="colorMode"
                :disabled-color-modes="unavailableColorModes"
                :point-size="view.pointSize"
                :edl="view.settings.edl"
                :edl-supported="edlSupported"
                :point-budget="view.settings.pointBudget"
                :auto-budget-reason="autoBudgetReason"
                :elevation-bounds="elevationBounds"
                :elevation-range="view.settings.elevationRange"
                :color-ramp="view.settings.colorRamp"
                :disabled="!handle"
                :background="sceneBackground.background.value"
                @update:color-mode="views.update(siteId, { colorMode: $event })"
                @update:point-size="views.update(siteId, { pointSize: $event })"
                @update:background="sceneBackground.set($event)"
                @change="changeSettings"
              >
                <ShowClassesPanel
                  :visibility="view.classes"
                  :counts="classCounts"
                  :disabled="!handle"
                  @update:visibility="views.update(siteId, { classes: $event })"
                />
              </DisplayPanel>
            </template>
            <template #measure>
              <MeasureToolPanel
                :tool="measureTool"
                :crs="crs"
                :readonly="readonly"
                :site="sceneSite"
                :save="annotationStore.create"
                :ready="!!handle"
              />
            </template>
            <template #annotate>
              <SceneAnnotationPanel
                :store="annotationStore"
                :annotate="annotate"
                :project-id="id"
                :placements="scene.placed"
                :outside="scene.outside"
                :readonly="readonly"
                :editor="auth.isEditor.value"
                :can-pick="canAnnotate"
              />
            </template>
            <template #cut>
              <CutPanel
                :site-id="siteId"
                :project-id="id"
                :viewer="raw"
                :readonly="readonly"
                @recipe-changed="onRecipeChanged"
              />
            </template>
            <template #filter>
              <FilterPanel
                :site-id="siteId"
                :project-id="id"
                :viewer="raw"
                :readonly="readonly"
                :from-view="hiddenClassCount > 0 ? shownClasses.step.value.op : null"
                @preview="filterPreview = $event"
                @recipe-changed="onRecipeChanged"
              />
            </template>
            <template #polygon>
              <PolygonPanel
                :site-id="siteId"
                :project-id="id"
                :viewer="raw"
                :readonly="readonly"
                @recipe-changed="onRecipeChanged"
              />
            </template>
            <template #recipe>
              <RecipePanel
                :site-id="siteId"
                :project-id="id"
                :viewer="raw"
                :readonly="readonly"
                @recipe-changed="onRecipeChanged"
              />
            </template>
          </EditorSidePanel>
        </aside>
      </div>

      <ExportDialog
        v-if="exportOpen && !readonly"
        :site-name="site.name"
        :site-id="site.id"
        :project-id="id"
        :point-count="site.pointCount"
        :crs="site.crs"
        :entry="exportEntry"
        @submit="submitExport"
        @close="exportOpen = false"
      />
    </template>
  </section>
</template>

<style scoped>
.editor-stage.hide-ann-labels :deep(.scene-marker .label),
.editor-stage.hide-ann-labels :deep(.shape-label) {
  display: none;
}
/* Hidden annotations; one being placed (pending) still shows. */
.editor-stage.hide-annotations :deep(.scene-marker:not(.pending)),
.editor-stage.hide-annotations :deep(.scene-shapes) {
  display: none;
}

.export-banner {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-4);
  border-bottom: 1px solid #3ee8d0;
  background: rgb(62 232 208 / 10%);
  font-size: var(--text-sm);
}
.export-banner span {
  flex: 1;
}
.editing,
.editing:hover {
  border-color: var(--color-warning);
  background: rgb(227 179 65 / 15%);
  color: var(--color-warning);
}
.editor-page {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.editor-state {
  padding: var(--space-5) var(--space-4);
}

.editor-aside {
  position: relative;
  display: flex;
  flex: none;
  flex-direction: column;
  width: var(--panel-w);
  min-height: 0;
  border-left: 1px solid var(--color-border);
  background: var(--color-surface);
}

.editor-aside.closed {
  display: none;
}

.aside-head {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3);
  border-bottom: 1px solid var(--color-border);
}

.back {
  justify-self: start;
}

.aside-title {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
}

.aside-title h1 {
  min-width: 0;
  font-size: var(--text-lg);
  overflow-wrap: anywhere;
}

.project-name {
  margin: 0;
  font-size: var(--text-sm);
}

.site-list {
  display: grid;
  max-height: 9rem;
  overflow-y: auto;
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
}

.site-link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: var(--space-1) var(--space-2);
  color: var(--color-text);
  font-size: var(--text-sm);
  text-decoration: none;
}

.site-link:nth-child(even) {
  background: var(--color-row-alt);
}

.site-link[aria-current='page'] {
  background: var(--color-surface-raised);
  box-shadow: inset 3px 0 0 var(--color-accent);
  font-weight: 600;
}

.here-now {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
  font-size: var(--text-sm);
}

.here-person {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  padding: 0 var(--space-2);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
}

.here-person small {
  color: var(--color-text-muted);
}

.here-person.editing {
  border-color: var(--color-warning);
}

.other-editing {
  margin: 0;
  padding: var(--space-2);
  border: 1px solid var(--color-warning);
  border-radius: var(--radius);
  background: rgb(227 179 65 / 10%);
  font-size: var(--text-sm);
}

.site-note {
  margin-bottom: var(--space-3);
}

.aside-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.aside-tabs {
  flex: 1;
  min-height: 0;
}

.aside-tabs.side-panel {
  position: static;
  width: auto;
  max-height: none;
  border-top: 0;
  border-left: 0;
  box-shadow: none;
}

.panel-toggle {
  position: absolute;
  top: var(--space-3);
  right: var(--space-3);
  z-index: 20;
  box-shadow: 0 2px 10px rgb(0 0 0 / 40%);
}

.panel-toggle[aria-expanded='true'] {
  border-color: var(--color-accent);
  color: var(--color-accent);
}

.stale-banner {
  display: flex;
  flex: none;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-4);
  border-bottom: 1px solid var(--color-warning);
  background: rgb(227 179 65 / 12%);
  color: var(--color-warning);
  font-size: var(--text-sm);
}

.stale-banner p {
  flex: 1;
}

.failed-banner {
  border-bottom-color: var(--color-danger);
  background: rgb(255 128 120 / 10%);
  color: var(--color-danger);
}

.readonly-badge {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: var(--space-1);
  align-self: center;
  padding: 0 var(--space-2);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-weight: 600;
}

.stale-banner strong {
  color: var(--color-text);
}

.editor-body {
  position: relative;
  display: flex;
  flex: 1;
  min-height: 0;
}

.editor-stage {
  position: relative;
  flex: 1;
  min-width: 0;
  background: var(--scene-bg, #000);
}

.stage-legend {
  position: absolute;
  bottom: var(--space-3);
  left: var(--space-3);
  z-index: 2;
}

.filter-preview {
  margin-bottom: var(--space-2);
  border-color: var(--color-warning);
}

.classes-chip {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-1) var(--space-1) var(--space-1) var(--space-3);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  background: var(--color-overlay);
  font-size: var(--text-sm);
}

.classes-chip button {
  min-height: 1.5rem;
  border-radius: 999px;
  font-size: var(--text-xs);
}

.background-toggle {
  gap: var(--space-1);
}

.bg-dot {
  width: 0.875rem;
  height: 0.875rem;
  border: 1px solid var(--color-border-strong);
  border-radius: 50%;
}

.stage-message {
  position: absolute;
  top: 50%;
  left: 50%;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-3);
  width: min(100% - 2rem, 26rem);
  text-align: center;
  transform: translate(-50%, -50%);
}

.stage-message h2 {
  font-size: var(--text-xl);
}

.stage-message progress {
  max-width: 18rem;
}

.stage-overlay {
  position: absolute;
  top: var(--space-3);
  left: var(--space-3);
  z-index: 2;
}

@media (max-width: 899px) {
  .editor-body {
    flex-direction: column;
  }

  .editor-aside {
    width: auto;
    max-height: 50%;
    border-left: 0;
    border-top: 1px solid var(--color-border);
  }

  .stage-legend {
    top: var(--space-3);
    bottom: auto;
  }
}
.hotkey-feedback {
  position: absolute;
  bottom: var(--space-5);
  left: 50%;
  z-index: 5;
  margin: 0;
  padding: var(--space-1) var(--space-3);
  border: 1px solid rgb(255 255 255 / 15%);
  border-radius: 999px;
  background: rgb(12 16 22 / 85%);
  color: #fff;
  font-size: var(--text-sm);
  white-space: nowrap;
  pointer-events: none;
  transform: translateX(-50%);
}
.feedback-leave-active {
  transition: opacity 0.3s;
}
.feedback-leave-to {
  opacity: 0;
}
.size-note {
  margin: var(--space-2) 0 0;
  font-size: var(--text-sm);
}
.size-note.warn {
  color: var(--color-warning);
}
.size-note.over {
  color: var(--color-danger, #f87171);
}
</style>
