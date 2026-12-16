<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { AnnotationPanel, MapAnnotations, useAnnotations } from '@/features/annotations'
import AnnotationMarkers from '@/features/annotations/AnnotationMarkers.vue'
import { useAuth } from '@/features/auth/useAuth'
import { createHttpMapApi } from '@/features/map/api'
import BaseLayerSwitch from '@/features/map/BaseLayerSwitch.vue'
import ConfirmDialog from '@/features/map/ConfirmDialog.vue'
import { describeMapError } from '@/features/map/errors'
import FootprintMap, { type BaseLayerId } from '@/features/map/FootprintMap.vue'
import { formatArea, formatBytes, formatPointCount } from '@/features/map/format'
import { describeCrs, useLayers } from '@/features/map/layers'
import L from '@/features/map/leaflet'
import MapIcon from '@/features/map/MapIcon.vue'
import MapSidePanel, { type MapPanelTab } from '@/features/map/MapSidePanel.vue'
import SiteNameDialog from '@/features/map/SiteNameDialog.vue'
import { polygonAreaKm2 } from '@/features/map/siteGeometry'
import type { LonLat, SiteProperties } from '@/features/map/types'
import { useFootprints } from '@/features/map/useFootprints'
import { editingProject } from '@/features/projects/editing'
import LockBanner from '@/features/projects/LockBanner.vue'
import { useProjectLock } from '@/features/projects/useProjectLock'
import AppIcon from '@/shared/AppIcon.vue'
import PanelResizeHandle from '@/shared/PanelResizeHandle.vue'
import { NARROW_VIEWPORT, useMediaQuery } from '@/shared/useMediaQuery'
import { useResizablePanel } from '@/shared/useResizablePanel'

import ExportsPanel from './ExportsPanel.vue'
import InspectPanel from './InspectPanel.vue'
import polygonClipping from 'polygon-clipping'

import { SITE_COLORS, ringContains, ringToLatLngs, tileCode } from './mapStyle'
import OverviewLayer from './OverviewLayer.vue'
import NoteBox from '@/features/people/NoteBox.vue'
import { ago, doing, editingIn, usePeople } from '@/features/people/usePresence'
import { updateProject } from '@/features/projects/api'

import ProjectManage from './ProjectManage.vue'
import ProjectsPanel from './ProjectsPanel.vue'
import { useWorkspace } from './useWorkspace'

/**
 * The map of the app. The map on the left only shows; everything to read or do is in the panel
 * on the right. The URL says what to look at (`?project=<id>`, `?view=exports`,
 * plus what to bring into view, kept in memory: site, tile, annotation or export); the role and
 * Edit (the lock) say
 * which tools work.
 */
const route = useRoute()
const router = useRouter()
const auth = useAuth()
const api = createHttpMapApi()
const workspace = useWorkspace()

const query = (key: string) => (typeof route.query[key] === 'string' ? route.query[key] : '')
const projectId = computed(() => query('project'))
// What to bring into view, in the URL (`&focus=site:<id>|tile:<id>|annotation:<id>|export:<id>`):
// each Show is a history entry, so Back returns to the previous focus, and a shared link (even
// through the login page) opens on it. Showing the same thing again re-applies it in place.
const focus = computed(() => query('focus'))
const focusAgain = ref(0)
// Every arrival of a focus (a Show, Back, a link) applies it, even one seen before.
watch(
  () => route.fullPath,
  () => (focusAgain.value += 1),
)
const open = computed(() => workspace.find(projectId.value))
const view = computed(() =>
  projectId.value ? 'project' : query('view') === 'exports' ? 'exports' : 'home',
)

function navigate(
  project: string | null,
  focusTarget?: string,
  extra: Record<string, string> = {},
) {
  const next: Record<string, string> = { ...extra }
  if (project) next.project = project
  if (focusTarget) next.focus = focusTarget
  const current = Object.fromEntries(
    Object.entries(route.query).filter(
      (entry): entry is [string, string] => typeof entry[1] === 'string' && !!entry[1],
    ),
  )
  if (JSON.stringify(next) === JSON.stringify(current)) focusAgain.value += 1
  else void router.push({ path: '/', query: next })
}

/** Drop the focus from the URL (in place: unselecting is not a step to go Back to). */
function clearFocus(): void {
  if (!route.query.focus) return
  const rest = { ...route.query }
  delete rest.focus
  void router.replace({ path: '/', query: rest })
}

// ---- editing: one project at a time, only after Edit (looking never takes the lock) ----
const editingId = editingProject
watch(projectId, (id) => {
  // Only while on the map: leaving for the 3D view of the same project keeps editing on.
  if (route.path === '/' && editingId.value && editingId.value !== id) editingId.value = null
})
const lock = useProjectLock(() => editingId.value ?? '', {
  readonly: () => !editingId.value || !auth.isEditor.value,
})
const editing = computed(() => !!projectId.value && editingId.value === projectId.value)
const canEdit = computed(() => auth.isEditor.value && editing.value && lock.state.value === 'held')
function toggleEdit(): void {
  editingId.value = editing.value ? null : projectId.value
}

// ---- the open project, drawn in full ----
const { collection, loaded, loading, error, tiles, sites, reload } = useFootprints(
  api,
  () => projectId.value,
  (id) => workspace.projects.value.find((p) => p.project.id === id)?.features ?? null,
)
const layerState = useLayers(collection)
const annotations = useAnnotations(() => projectId.value)
const siteNames = computed(() =>
  Object.fromEntries(sites.value.map((site) => [site.id, site.name])),
)
const projectExports = computed(() =>
  workspace.exports.value.filter((e) => e.projectId === projectId.value),
)

// ---- map and panel ----
const fmap = useTemplateRef('fmap')
const inspect = useTemplateRef('inspect')
const leaflet = computed<L.Map | null>(() => fmap.value?.leafletMap ?? null)
// Imagery first; the choice is remembered per browser.
const BASE_KEY = 'pce.map.base'
const baseLayer = ref<BaseLayerId>(localStorage.getItem(BASE_KEY) === 'osm' ? 'osm' : 'esri')
watch(baseLayer, (id) => localStorage.setItem(BASE_KEY, id))
const narrow = useMediaQuery(NARROW_VIEWPORT)
const panelOpen = ref(true)
const { width: panelWidth, startResize } = useResizablePanel('pce.map.panelWidth', {
  onResized: () => leaflet.value?.invalidateSize(),
})
const projectTab = ref<MapPanelTab>('tiles')
const highlightId = ref<string | null>(null)
const show = reactive({ tiles: true, sites: true, annotations: true, exports: true })
const selectedExportId = ref<string | null>(null)

// With a project open, the map shows that project only.
const shownProjects = computed(() =>
  projectId.value
    ? workspace.projects.value.filter((p) => p.project.id === projectId.value)
    : workspace.projects.value.filter((p) => workspace.isVisible(p.project.id)),
)
const overviewProjects = computed(() => (projectId.value ? [] : shownProjects.value))
const liveProjects = computed(() => new Set(workspace.projects.value.map((p) => p.project.id)))
const overviewExports = computed(() =>
  projectId.value ? projectExports.value : workspace.visibleExports.value,
)
const overviewAnnotations = computed(() => overviewProjects.value.flatMap((p) => p.rawAnnotations))
const legend = shownProjects

function fit(bounds: L.LatLngBounds | null | undefined): void {
  if (bounds?.isValid()) leaflet.value?.fitBounds(bounds, { padding: [30, 30], maxZoom: 17 })
}
function projectBounds(id: string): L.LatLngBounds {
  const bounds = L.latLngBounds([])
  for (const f of workspace.find(id)?.features ?? []) {
    if (f.properties.kind === 'tile' || f.properties.kind === 'site')
      bounds.extend(L.latLngBounds(ringToLatLngs(f.geometry.coordinates[0] ?? [])))
  }
  return bounds
}
function zoomAll(): void {
  const bounds = L.latLngBounds([])
  for (const p of legend.value) bounds.extend(projectBounds(p.project.id))
  fit(bounds)
}

// ---- a click on the map: a popup of everything there, each with its Go to ----
interface PopupAction {
  label: string
  run: () => void
  primary?: boolean
  /** Shown but off, with this reason as its tooltip. */
  disabledReason?: string
}
function popupEntry(title: string, lines: string[], actions: PopupAction[], color?: string) {
  const entry = document.createElement('div')
  entry.className = 'lz-pop-entry'
  const head = document.createElement('strong')
  if (color) {
    const swatch = document.createElement('span')
    swatch.className = 'lz-pop-swatch'
    swatch.style.background = color
    head.append(swatch)
  }
  head.append(title)
  entry.append(head)
  for (const line of lines)
    entry.append(Object.assign(document.createElement('small'), { textContent: line }))
  const row = document.createElement('div')
  row.className = 'lz-pop-actions'
  for (const action of actions) {
    const button = document.createElement('button')
    button.type = 'button'
    button.textContent = action.label
    if (action.primary) button.className = 'primary'
    if (action.disabledReason) {
      button.disabled = true
      button.title = action.disabledReason
    }
    button.onclick = () => {
      leaflet.value?.closePopup()
      action.run()
    }
    row.append(button)
  }
  entry.append(row)
  return entry
}
const open3d = (project: string, site: string) =>
  void router.push(`/projects/${encodeURIComponent(project)}/sites/${encodeURIComponent(site)}`)

function onMapClick(event: L.LeafletMouseEvent): void {
  if (pickingTiles.value) {
    const { lat, lng } = event.latlng.wrap()
    pickTileAt(lng, lat)
    return
  }
  if (drawing.value || annotating.value || inspectActive.value) return
  const { lat, lng } = event.latlng
  const inside = (ring: readonly (readonly number[])[] | undefined) =>
    !!ring && ringContains(ring, lng, lat)
  const entries: HTMLElement[] = []
  const shown = shownProjects.value
  for (const p of shown) {
    for (const f of p.features) {
      const s = f.properties
      if (s.kind !== 'site' || !inside(f.geometry.coordinates[0])) continue
      entries.push(
        popupEntry(
          s.name,
          [
            `Site · ${s.status}${s.pointCount ? ` · ${formatPointCount(s.pointCount)} points` : ''}`,
            p.project.name,
          ],
          [
            { label: 'Open in 3D', run: () => open3d(p.project.id, s.id), primary: true },
            { label: 'Show', run: () => navigate(p.project.id, `site:${s.id}`) },
            ...(p.project.id === projectId.value &&
            auth.isEditor.value &&
            s.layerId &&
            layerState.activeId.value &&
            s.layerId !== layerState.activeId.value
              ? [
                  {
                    label: 'Copy to active survey',
                    run: () => copySite(s.id),
                    disabledReason: canEdit.value ? undefined : 'Press Edit first',
                  },
                ]
              : []),
          ],
          SITE_COLORS[s.status],
        ),
      )
    }
  }
  if (projectId.value) {
    for (const f of collection.value.features) {
      const t = f.properties
      if (t.kind !== 'tile' || !inside(f.geometry.coordinates[0])) continue
      if (t.layerId !== layerState.activeId.value && layerState.activeId.value) continue
      entries.push(
        popupEntry(
          t.name,
          [
            `Tile · ${t.layerLabel ?? ''} · ${describeCrs(t.crs)}`,
            `${formatPointCount(t.pointCount)} points${t.sizeBytes ? ` · ${formatBytes(t.sizeBytes)}` : ''}`,
          ],
          [
            ...(auth.isEditor.value
              ? [
                  {
                    label: 'Make site',
                    run: () => siteFromTile(t.id),
                    primary: canEdit.value,
                    disabledReason: canEdit.value ? undefined : 'Press Edit first',
                  },
                ]
              : []),
            { label: 'Show in list', run: () => navigate(projectId.value, `tile:${t.id}`) },
          ],
        ),
      )
    }
  }
  for (const p of shown) {
    if (p.project.id === projectId.value) continue
    const hit = p.features.some(
      (f) =>
        f.properties.kind === 'tile' &&
        f.properties.inDefaultLayer !== false &&
        inside(f.geometry.coordinates[0]),
    )
    if (!hit) continue
    entries.push(
      popupEntry(
        p.project.name,
        [`Project · ${p.project.tileCount} tiles · ${p.project.siteCount} sites`],
        [{ label: 'Go to project', run: () => navigate(p.project.id), primary: true }],
        p.color,
      ),
    )
  }
  if (show.exports) {
    for (const r of overviewExports.value) {
      if (!r.polygon || !inside(r.polygon)) continue
      entries.push(
        popupEntry(
          r.filename,
          [`Export · ${r.siteName} · ${formatBytes(r.sizeBytes)}`],
          [{ label: 'Show export', run: () => navigate(r.projectId, `export:${r.id}`) }],
          '#3ee8d0',
        ),
      )
    }
  }
  if (!entries.length) return
  const box = document.createElement('div')
  box.className = 'lz-pop'
  box.append(...entries)
  L.popup({ maxWidth: 320, className: 'lz-popup' })
    .setLatLng(event.latlng)
    .setContent(box)
    .openOn(leaflet.value!)
}
function annotationPopup(id: string): void {
  const entry = overviewProjects.value.find((p) => p.annotations.some((a) => a.id === id))
  const note = entry?.annotations.find((a) => a.id === id)
  if (!entry || !note || !note.lonlat.length) return
  const projectIdOf = entry.project.id
  const latlng = L.latLngBounds(ringToLatLngs(note.lonlat)).getCenter()
  const box = document.createElement('div')
  box.className = 'lz-pop'
  box.append(
    popupEntry(
      note.title,
      [`Annotation · ${entry.project.name}`, note.note].filter(Boolean),
      [{ label: 'Go to', run: () => navigate(projectIdOf, `annotation:${id}`), primary: true }],
      entry.color,
    ),
  )
  L.popup({ maxWidth: 320, className: 'lz-popup' })
    .setLatLng(latlng)
    .setContent(box)
    .openOn(leaflet.value!)
}
// Labels can be hidden without hiding what they name (tile outlines, annotation pins).
const labels = reactive(
  JSON.parse(localStorage.getItem('pce.map.labels') ?? 'null') ?? {
    tiles: true,
    annotations: true,
  },
) as { tiles: boolean; annotations: boolean }
watch(labels, (value) => localStorage.setItem('pce.map.labels', JSON.stringify(value)))

// The compass: the map turns with Shift + wheel or two fingers; a click puts north up again.
const bearing = ref(0)
const onRotate = () => (bearing.value = leaflet.value?.getBearing() ?? 0)
// WGS84 under the cursor (decimal degrees, 6 places: about 10 cm).
const cursor = ref<{ lat: number; lon: number } | null>(null)
const onCursor = (event: L.LeafletMouseEvent) => {
  const { lat, lng } = event.latlng.wrap()
  cursor.value = { lat, lon: lng }
}
const onCursorOut = () => (cursor.value = null)
function resetNorth(): void {
  leaflet.value?.setBearing(0, { animate: true, duration: 0.4 })
}
watch(leaflet, (m, old) => {
  old?.off('click', onMapClick)
  old?.off('rotate', onRotate)
  old?.off('mousemove', onCursor)
  old?.off('mouseout', onCursorOut)
  m?.on('click', onMapClick)
  m?.on('rotate', onRotate)
  m?.on('mousemove', onCursor)
  m?.on('mouseout', onCursorOut)
})

// ---- focus from the URL ----
let appliedFocus = ''
let fittedProject = ''
function applyFocus(): void {
  const key = `${projectId.value}|${focus.value}|${focusAgain.value}`
  if (!leaflet.value) return
  const [kind, id] = focus.value.split(':') as [string, string | undefined]
  if (!focus.value) {
    if (projectId.value && loaded.value && fittedProject !== projectId.value) {
      fittedProject = projectId.value
      setTimeout(() => fmap.value?.fitToData())
    } else if (!projectId.value && workspace.loaded.value && appliedFocus !== key) {
      zoomAll()
    } else return
    appliedFocus = key
    return
  }
  if (appliedFocus === key || !id) return
  if (kind === 'export') {
    const record = workspace.exports.value.find((e) => e.id === id)
    if (!record) return
    const orphan = !workspace.find(record.projectId)
    // An export of a deleted project is shown in the exports list, on its own.
    if (orphan) {
      if (projectId.value || query('view') !== 'exports') {
        void router.replace({ path: '/', query: { view: 'exports', focus: focus.value } })
        return
      }
      selectedExportId.value = id
      show.exports = true
      appliedFocus = key
      setTimeout(() => fit(L.latLngBounds(ringToLatLngs(record.polygon ?? []))))
      return
    }
    // An export is shown inside its project (the old export map links carry no project).
    if (record.projectId !== projectId.value) {
      void router.replace({ path: '/', query: { project: record.projectId, focus: focus.value } })
      return
    }
    if (!loaded.value) return
    selectedExportId.value = id
    show.exports = true
    projectTab.value = 'exports'
    fittedProject = projectId.value
    // After the project map's own fit to its freshly loaded tiles.
    setTimeout(() => fit(L.latLngBounds(ringToLatLngs(record.polygon ?? []))))
  } else if (kind === 'site' || kind === 'tile') {
    if (!loaded.value) return
    fittedProject = projectId.value
    projectTab.value = kind === 'site' ? 'sites' : 'tiles'
    highlightId.value = id
    setTimeout(() => fmap.value?.focusFeature(id))
  } else if (kind === 'annotation') {
    if (!annotations.loaded.value || !loaded.value) return
    fittedProject = projectId.value
    projectTab.value = 'annotations'
    setTimeout(() => annotations.select(id, { focus: true }))
  }
  appliedFocus = key
}
watch(
  [
    focus,
    focusAgain,
    projectId,
    loaded,
    () => annotations.loaded.value,
    () => workspace.loaded.value,
    leaflet,
  ],
  applyFocus,
)
// `?tab=` from the old pages' redirects.
watch(
  () => query('tab'),
  (tab) => {
    if (['tiles', 'sites', 'annotations', 'exports'].includes(tab))
      projectTab.value = tab as MapPanelTab
    if (tab === 'exports' && !projectId.value)
      void router.replace({ path: '/', query: { view: 'exports' } })
  },
  { immediate: true },
)
watch(focus, (value) => {
  if (!value.startsWith('export:')) selectedExportId.value = null
})
watch(projectId, () => {
  if (!focus.value && !query('tab')) projectTab.value = 'tiles'
})
watch(annotations.selectedId, (id, previous) => {
  if (id) projectTab.value = 'annotations'
  // Unselecting the focused annotation drops the focus (not a reload that forgot another one).
  else if (previous && focus.value === `annotation:${previous}`) clearFocus()
})
function showExport(id: string | null): void {
  const record = workspace.exports.value.find((e) => e.id === id)
  if (record && !workspace.find(record.projectId))
    navigate(null, `export:${record.id}`, { view: 'exports' })
  else if (record) navigate(record.projectId, `export:${record.id}`)
  else {
    selectedExportId.value = null
    clearFocus()
  }
}

// ---- search ----
const search = ref('')
interface Hit {
  label: string
  detail: string
  project: string
  focus?: string
}
const hits = computed<Hit[]>(() => {
  const q = search.value.trim().toLowerCase()
  if (q.length < 2) return []
  const out: Hit[] = []
  for (const { project, features, annotations: notes } of workspace.projects.value) {
    if (project.name.toLowerCase().includes(q))
      out.push({ label: project.name, detail: 'Project', project: project.id })
    for (const f of features) {
      const p = f.properties
      if ((p.kind === 'site' || p.kind === 'tile') && p.name.toLowerCase().includes(q))
        out.push({
          label: p.name,
          detail: `${p.kind === 'site' ? 'Site' : 'Tile'} · ${project.name}`,
          project: project.id,
          focus: `${p.kind}:${p.id}`,
        })
    }
    for (const a of notes)
      if (a.title.toLowerCase().includes(q))
        out.push({
          label: a.title,
          detail: `Annotation · ${project.name}`,
          project: project.id,
          focus: `annotation:${a.id}`,
        })
  }
  for (const r of workspace.exports.value)
    if (r.filename.toLowerCase().includes(q))
      out.push({
        label: r.filename,
        detail: 'Export',
        project: r.projectId,
        focus: `export:${r.id}`,
      })
  return out.slice(0, 40)
})
function pickHit(hit: Hit): void {
  search.value = ''
  navigate(hit.project, hit.focus)
}

// ---- tasks: while one runs, the panel shows only it ----
const inspectActive = ref(false)
const inspectTarget = ref<string | null>(null)
const drawing = ref(false)
const annotating = ref(false)
const task = computed(() =>
  inspectActive.value
    ? 'inspect'
    : drawing.value
      ? 'draw'
      : pickingTiles.value
        ? 'tiles'
        : enteringBox.value
          ? 'coords'
          : annotating.value
            ? 'annotate'
            : null,
)

// Drawing: clicks near a tile corner land on it (off by default, remembered per browser).
const snapCorners = ref(localStorage.getItem('pce.map.snap') === '1')
watch(snapCorners, (on) => localStorage.setItem('pce.map.snap', on ? '1' : '0'))

// A site of several tiles: click tiles of one survey on the map, then make their union a site.
const pickingTiles = ref(false)
const pickedTiles = ref<string[]>([])
const pickError = ref<string | null>(null)
const tileFeature = (id: string) =>
  collection.value.features.find((f) => f.properties.kind === 'tile' && f.properties.id === id)
function startPickingTiles(): void {
  if (!canEdit.value) return
  drawing.value = false
  pickedTiles.value = []
  pickError.value = null
  pickingTiles.value = true
}
function stopPickingTiles(): void {
  pickingTiles.value = false
  pickedTiles.value = []
  pickError.value = null
}
function pickTileAt(lng: number, lat: number): void {
  const hits = collection.value.features.filter(
    (f) => f.properties.kind === 'tile' && ringContains(f.geometry.coordinates[0] ?? [], lng, lat),
  )
  // Where surveys overlap, the active survey's tile (or the one already being picked).
  const firstLayer = pickedTiles.value.length
    ? (tileFeature(pickedTiles.value[0]!)?.properties as { layerId: string | null } | undefined)
        ?.layerId
    : layerState.activeId.value
  const hit =
    hits.find((f) => (f.properties as { layerId: string | null }).layerId === firstLayer) ?? hits[0]
  if (!hit || hit.properties.kind !== 'tile') return
  const id = hit.properties.id
  pickError.value = null
  if (pickedTiles.value.includes(id)) {
    pickedTiles.value = pickedTiles.value.filter((tile) => tile !== id)
    return
  }
  if (pickedTiles.value.length && hit.properties.layerId !== firstLayer) {
    pickError.value = 'A site uses one survey: pick tiles of the same survey.'
    return
  }
  pickedTiles.value = [...pickedTiles.value, id]
}
// A site from typed WGS84 bounds (south, north, west, east), previewed on the map.
const enteringBox = ref(false)
const box = reactive({ south: '', north: '', west: '', east: '' })
const fixed = (value: number) => String(Math.round(value * 1e6) / 1e6)
function startEnteringBox(): void {
  if (!canEdit.value) return
  drawing.value = false
  stopPickingTiles()
  // Start from the middle third of the view, so the preview is on screen.
  const view = leaflet.value?.getBounds()
  if (view) {
    const dLat = (view.getNorth() - view.getSouth()) / 3
    const dLon = (view.getEast() - view.getWest()) / 3
    box.south = fixed(view.getSouth() + dLat)
    box.north = fixed(view.getNorth() - dLat)
    box.west = fixed(view.getWest() + dLon)
    box.east = fixed(view.getEast() - dLon)
  }
  enteringBox.value = true
}
const boxProblem = computed(() => {
  const [s, n, w, e] = [box.south, box.north, box.west, box.east].map(Number)
  if (
    [s, n, w, e].some((v) => !Number.isFinite(v)) ||
    [box.south, box.north, box.west, box.east].some((v) => v.trim() === '')
  )
    return 'Enter four numbers in decimal degrees.'
  if (s! < -90 || n! > 90 || w! < -180 || e! > 180)
    return 'Latitudes go from -90 to 90, longitudes from -180 to 180.'
  if (!(n! > s!)) return 'North must be greater than south.'
  if (!(e! > w!)) return 'East must be greater than west.'
  return null
})
const boxRing = computed<LonLat[] | null>(() => {
  if (boxProblem.value) return null
  const [s, n, w, e] = [box.south, box.north, box.west, box.east].map(Number) as [
    number,
    number,
    number,
    number,
  ]
  return [
    [w, s],
    [e, s],
    [e, n],
    [w, n],
  ]
})
watch(boxRing, (ring) => {
  if (enteringBox.value) pending.value = ring
})
watch(enteringBox, (on) => {
  if (on) pending.value = boxRing.value
  else if (!nameDialog.value) pending.value = null
})
function siteFromBox(): void {
  if (!canEdit.value || !boxRing.value) return
  pending.value = boxRing.value
  pendingLayerId.value = layerState.activeId.value
  pendingName.value = null
  nameError.value = null
  enteringBox.value = false
  nameDialog.value = { mode: 'create' }
}
function zoomToBox(): void {
  if (boxRing.value) fit(L.latLngBounds(ringToLatLngs(boxRing.value)))
}

const pickedNames = computed(() =>
  pickedTiles.value.map((id) => {
    const p = tileFeature(id)?.properties
    return p && p.kind === 'tile' ? tileCode(p.name) : id
  }),
)
const METRES_PER_DEGREE = 111_320

/** The ring scaled about its middle so each side moves out by 1 % of the shorter side (≥ 1 m). */
function grownRing(ring: [number, number][]): [number, number][] {
  const points = ring.length > 1 ? ring.slice(0, -1) : ring
  if (points.length < 3) return ring
  const lon0 = points.reduce((s, p) => s + p[0], 0) / points.length
  const lat0 = points.reduce((s, p) => s + p[1], 0) / points.length
  const cos = Math.cos((lat0 * Math.PI) / 180)
  const metres = (a: [number, number], b: [number, number]) =>
    Math.hypot((a[0] - b[0]) * METRES_PER_DEGREE * cos, (a[1] - b[1]) * METRES_PER_DEGREE)
  const sides = points.map((p, i) => metres(p, points[(i + 1) % points.length]!))
  const shorter = Math.min(...sides)
  if (!(shorter > 0)) return ring
  const grow = Math.max(1, shorter * 0.01)
  const scale = 1 + (2 * grow) / shorter
  const grown = points.map(
    ([lon, lat]) => [lon0 + (lon - lon0) * scale, lat0 + (lat - lat0) * scale] as [number, number],
  )
  return [...grown, grown[0]!]
}

/** Drop the vertices that lie on a straight line between their neighbours (within 0.5 m). */
function simplifyRing(ring: [number, number][]): [number, number][] {
  let points = ring.length > 1 ? ring.slice(0, -1) : ring.slice()
  const lat0 = points.reduce((s, p) => s + p[1], 0) / Math.max(points.length, 1)
  const cos = Math.cos((lat0 * Math.PI) / 180)
  const xy = ([lon, lat]: [number, number]): [number, number] => [
    lon * METRES_PER_DEGREE * cos,
    lat * METRES_PER_DEGREE,
  ]
  let changed = true
  while (changed && points.length > 3) {
    changed = false
    for (let i = 0; i < points.length; i++) {
      const [ax, ay] = xy(points[(i + points.length - 1) % points.length]!)
      const [bx, by] = xy(points[i]!)
      const [cx, cy] = xy(points[(i + 1) % points.length]!)
      const length = Math.hypot(cx - ax, cy - ay)
      const offLine = length ? Math.abs((cx - ax) * (ay - by) - (ax - bx) * (cy - ay)) / length : 0
      if (offLine < 0.5) {
        points = points.filter((_, j) => j !== i)
        changed = true
        break
      }
    }
  }
  return points
}

function siteFromPickedTiles(): void {
  if (!canEdit.value || !pickedTiles.value.length) return
  // Footprints come from each file's point bounds, so neighbours leave slivers of a metre or
  // so between them: each tile is grown a little (1 % of its shorter side, at least 1 m)
  // before the union, which then closes those gaps.
  const rings = pickedTiles.value.map((id) => [
    grownRing((tileFeature(id)?.geometry.coordinates[0] ?? []) as [number, number][]),
  ])
  const union = polygonClipping.union(
    ...(rings as [polygonClipping.Polygon, ...polygonClipping.Polygon[]]),
  )
  if (union.length !== 1) {
    pickError.value = 'The tiles must touch each other to make one site.'
    return
  }
  const [outer, ...holes] = union[0]!
  if (holes.length || !outer) {
    pickError.value = 'The tiles leave a hole in the middle: a site cannot have one.'
    return
  }
  const first = tileFeature(pickedTiles.value[0]!)?.properties
  pending.value = simplifyRing(outer as [number, number][]) as LonLat[]
  pendingLayerId.value = first && first.kind === 'tile' ? first.layerId : layerState.activeId.value
  const codes = pickedNames.value
  pendingName.value =
    codes.length <= 3 ? codes.join(' + ') : `${codes[0]} + ${codes.length - 1} tiles`
  nameError.value = null
  pickingTiles.value = false
  nameDialog.value = { mode: 'create' }
}
function startInspect(kind: 'folder' | 'files', target: string | null): void {
  inspectTarget.value = target
  inspect.value?.choose(kind)
}

const pending = ref<LonLat[] | null>(null)
const nameDialog = ref<{ mode: 'create' } | { mode: 'rename'; site: SiteProperties } | null>(null)
const nameBusy = ref(false)
const nameError = ref<string | null>(null)
const deleteTarget = ref<SiteProperties | null>(null)
const deleteBusy = ref(false)
const deleteError = ref<string | null>(null)
const notice = ref<string | null>(null)
const pendingArea = computed(() => (pending.value ? polygonAreaKm2(pending.value) : null))
// A site made from one tile: its footprint, survey and code as the default name.
const pendingLayerId = ref<string | null>(null)
const pendingName = ref<string | null>(null)
/** A new site with the box of a site of another survey, built from the active survey. */
function copySite(siteId: string): void {
  if (!canEdit.value) return
  const feature = collection.value.features.find(
    (f) => f.properties.kind === 'site' && f.properties.id === siteId,
  )
  if (!feature || feature.properties.kind !== 'site') return
  const ring = (feature.geometry.coordinates[0] ?? []) as LonLat[]
  const last = ring[ring.length - 1]
  drawing.value = false
  pending.value =
    ring.length > 1 && ring[0]![0] === last![0] && ring[0]![1] === last![1]
      ? ring.slice(0, -1)
      : ring
  pendingLayerId.value = layerState.activeId.value
  const label = layerState.groups.value.find((g) => g.id === layerState.activeId.value)?.label
  pendingName.value = label
    ? `${feature.properties.name} (${label})`
    : `${feature.properties.name} copy`
  nameError.value = null
  nameDialog.value = { mode: 'create' }
}
function siteFromTile(tileId: string): void {
  if (!canEdit.value) return
  const feature = collection.value.features.find(
    (f) => f.properties.kind === 'tile' && f.properties.id === tileId,
  )
  if (!feature || feature.properties.kind !== 'tile') return
  const ring = (feature.geometry.coordinates[0] ?? []) as LonLat[]
  const last = ring[ring.length - 1]
  const open =
    ring.length > 1 && ring[0]![0] === last![0] && ring[0]![1] === last![1]
      ? ring.slice(0, -1)
      : ring
  drawing.value = false
  annotating.value = false
  pending.value = open
  pendingLayerId.value = feature.properties.layerId
  pendingName.value = tileCode(feature.properties.name)
  nameError.value = null
  nameDialog.value = { mode: 'create' }
}

function startDrawing(): void {
  if (!canEdit.value) return
  annotating.value = false
  drawing.value = true
}
function onDraw(polygon: LonLat[]): void {
  drawing.value = false
  if (!canEdit.value) return
  pending.value = polygon
  nameError.value = null
  nameDialog.value = { mode: 'create' }
}
function closeNameDialog(): void {
  pickedTiles.value = []
  nameDialog.value = null
  pending.value = null
  pendingLayerId.value = null
  pendingName.value = null
  nameError.value = null
}
async function refresh(): Promise<void> {
  await Promise.all([reload(), workspace.reload()])
}
async function submitName(name: string): Promise<void> {
  const dialog = nameDialog.value
  if (!dialog || !canEdit.value) return
  nameBusy.value = true
  nameError.value = null
  try {
    if (dialog.mode === 'create' && pending.value) {
      await api.createSite(projectId.value, {
        name,
        polygon: pending.value,
        layerId: pendingLayerId.value ?? layerState.activeId.value,
      })
      notice.value = `Site "${name}" created. Open it in 3D to build it.`
      projectTab.value = 'sites'
    } else if (dialog.mode === 'rename') {
      await api.renameSite(dialog.site.id, name)
      notice.value = `Site renamed to "${name}".`
    }
    closeNameDialog()
    await refresh()
  } catch (failure) {
    nameError.value = describeMapError(failure, { subject: 'site' })
  } finally {
    nameBusy.value = false
  }
}
const findSite = (id: string) => sites.value.find((site) => site.id === id)
function askRename(siteId: string): void {
  const site = findSite(siteId)
  if (!site || !canEdit.value) return
  nameError.value = null
  nameDialog.value = { mode: 'rename', site }
}
function askDelete(siteId: string): void {
  const site = findSite(siteId)
  if (!site || !canEdit.value) return
  deleteError.value = null
  deleteTarget.value = site
}
async function confirmDelete(): Promise<void> {
  const site = deleteTarget.value
  if (!site || !canEdit.value) return
  deleteBusy.value = true
  deleteError.value = null
  try {
    await api.deleteSite(site.id)
    deleteTarget.value = null
    notice.value = `Site "${site.name}" deleted.`
    await refresh()
  } catch (failure) {
    deleteError.value = describeMapError(failure, { subject: 'site' })
  } finally {
    deleteBusy.value = false
  }
}
function selectLayer(layerId: string): void {
  layerState.select(layerId)
  fmap.value?.fitToLayer(layerId)
}
// Who else is in this project now, and whether someone else holds its lock.
const { inProject } = usePeople()
const othersHere = computed(() => inProject(projectId.value))
const otherEditor = computed(() => {
  for (const person of othersHere.value) {
    const lock = editingIn(person, projectId.value)
    if (lock) return { username: person.username, since: lock.since }
  }
  return null
})
async function saveProjectNote(note: string): Promise<void> {
  await updateProject(projectId.value, { note })
  await workspace.reload()
}

// Removing a tile: its file goes, the sites built from it become stale (rebuild needed).
const tileToDelete = ref<{ id: string; name: string } | null>(null)
const tileBusy = ref(false)
const tileError = ref<string | null>(null)
function askDeleteTile(tileId: string): void {
  const feature = collection.value.features.find(
    (f) => f.properties.kind === 'tile' && f.properties.id === tileId,
  )
  if (!feature || feature.properties.kind !== 'tile' || !canEdit.value) return
  tileError.value = null
  tileToDelete.value = { id: tileId, name: feature.properties.name }
}
async function confirmDeleteTile(): Promise<void> {
  const tile = tileToDelete.value
  if (!tile || !canEdit.value || !api.deleteTile) return
  tileBusy.value = true
  tileError.value = null
  try {
    await api.deleteTile(projectId.value, tile.id)
    tileToDelete.value = null
    notice.value = `Tile "${tile.name}" deleted.`
    await refresh()
  } catch (failure) {
    tileError.value = describeMapError(failure)
  } finally {
    tileBusy.value = false
  }
}

async function onProjectDeleted(): Promise<void> {
  editingId.value = null
  navigate(null)
  await workspace.reload()
}
async function onUploaded(id: string): Promise<void> {
  await workspace.reload()
  if (id === projectId.value) await reload()
  else navigate(id)
  projectTab.value = 'tiles'
}
watch(canEdit, (can) => {
  if (can) return
  drawing.value = false
  annotating.value = false
  enteringBox.value = false
  stopPickingTiles()
  nameDialog.value = null
  deleteTarget.value = null
  pending.value = null
})

let noticeTimer: ReturnType<typeof setTimeout> | undefined
watch(notice, (message) => {
  clearTimeout(noticeTimer)
  if (message) noticeTimer = setTimeout(() => (notice.value = null), 4000)
})
function onKeydown(event: KeyboardEvent): void {
  if (event.key !== 'Escape') return
  drawing.value = false
  annotating.value = false
  enteringBox.value = false
  stopPickingTiles()
}
const formatDate = (iso: string | undefined) =>
  iso ? new Date(iso).toLocaleDateString(undefined, { dateStyle: 'medium' }) : '—'
const sitesReady = computed(() => sites.value.filter((s) => s.status === 'ready').length)

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  void workspace.reload()
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  leaflet.value?.off('click', onMapClick)
  clearTimeout(noticeTimer)
})
</script>

<template>
  <section class="home">
    <div
      class="map-stage"
      :class="{ 'hide-tile-labels': !labels.tiles, 'hide-ann-labels': !labels.annotations }"
    >
      <FootprintMap
        ref="fmap"
        :collection="collection"
        :base-layer="baseLayer"
        :drawing="drawing"
        :highlight-id="highlightId"
        :pending="pending"
        :active-layer-id="layerState.activeId.value"
        :project-crs="layerState.projectCrs.value"
        :tile-color="open?.color ?? null"
        :snap="snapCorners"
        :selected-tiles="pickedTiles"
        @hover="highlightId = $event"
        @draw="onDraw"
        @draw-end="drawing = false"
      />
      <OverviewLayer
        :map="leaflet"
        :projects="overviewProjects"
        :exports="overviewExports"
        :show="show"
        :selected-export-id="selectedExportId"
      />
      <AnnotationMarkers
        v-if="!projectId && show.annotations"
        :map="leaflet"
        :annotations="overviewAnnotations"
        @select="annotationPopup"
      />
      <MapAnnotations
        v-if="projectId"
        v-model:adding="annotating"
        :map="leaflet"
        :store="annotations"
        :readonly="!canEdit"
        :site-names="siteNames"
      />

      <button
        type="button"
        class="compass"
        :class="{ turned: Math.abs(bearing) > 0.5 }"
        :title="
          Math.abs(bearing) > 0.5
            ? `Turned ${Math.round(bearing)}°. Click to put north up. Shift + scroll or two fingers turn the map.`
            : 'North is up. Shift + scroll or two fingers turn the map.'
        "
        aria-label="Put north up"
        @click="resetNorth"
      >
        <svg
          viewBox="-20 -20 40 40"
          :style="{ transform: `rotate(${-bearing}deg)` }"
          aria-hidden="true"
        >
          <path d="M0 -15 L6 0 L-6 0 Z" fill="#e5484d" />
          <path d="M0 15 L6 0 L-6 0 Z" fill="#d9dee5" />
          <text y="-9" text-anchor="middle" font-size="7" font-weight="700" fill="#fff">N</text>
        </svg>
      </button>
      <div class="map-controls">
        <div class="label-toggles" role="group" aria-label="Labels">
          <button
            type="button"
            :aria-pressed="labels.tiles"
            title="Show or hide the tile codes (the outlines stay)"
            @click="labels.tiles = !labels.tiles"
          >
            <MapIcon name="grid" /> Tile codes
          </button>
          <button
            type="button"
            :aria-pressed="labels.annotations"
            title="Show or hide the annotation names (the pins stay)"
            @click="labels.annotations = !labels.annotations"
          >
            <MapIcon name="tag" /> Names
          </button>
        </div>
        <BaseLayerSwitch v-model="baseLayer" />
        <button type="button" title="Zoom to every shown project" @click="zoomAll">
          <MapIcon name="fit" /> All
        </button>
        <button
          v-if="projectId"
          type="button"
          title="Zoom to the open project"
          @click="fmap?.fitToData()"
        >
          <MapIcon name="fit" /> Project
        </button>
        <button
          type="button"
          class="panel-toggle"
          :aria-expanded="panelOpen"
          aria-controls="home-panel"
          @click="panelOpen = !panelOpen"
        >
          <AppIcon name="panel" /> Panel
        </button>
      </div>

      <p v-if="cursor" class="cursor-coords" aria-live="off">
        <span>Lat {{ cursor.lat.toFixed(6) }}</span>
        <span>Lon {{ cursor.lon.toFixed(6) }}</span>
        <small>WGS84</small>
      </p>
      <ul v-if="legend.length" class="legend" aria-label="Project colours">
        <li v-for="p in legend" :key="p.project.id" :class="{ open: p.project.id === projectId }">
          <span class="swatch" :style="{ background: p.color }" />{{ p.project.name }}
        </li>
      </ul>

      <p v-if="loading && !loaded && projectId" class="chip" role="status">Loading the project…</p>
      <p v-else-if="notice" class="chip success" role="status">{{ notice }}</p>
      <p v-else-if="error" class="chip danger" role="alert">
        {{ error }}
        <button type="button" class="ghost small" @click="reload">Retry</button>
      </p>
    </div>

    <aside
      id="home-panel"
      class="home-panel"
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

      <!-- A task holds the panel until it is done or cancelled. -->
      <div v-show="task === 'inspect'" class="pane">
        <InspectPanel
          ref="inspect"
          :map="leaflet"
          :projects="workspace.projects.value"
          :can-upload="auth.isEditor.value"
          :target-project-id="inspectTarget"
          @active="inspectActive = $event"
          @uploaded="onUploaded"
        />
      </div>
      <div v-if="task === 'draw'" class="pane task">
        <h2>Draw a site</h2>
        <p>
          Click one corner on the map, then the opposite corner. On a turned map the site turns with
          it.
        </p>
        <label class="check">
          <input v-model="snapCorners" type="checkbox" />
          Snap to tile corners
        </label>
        <button type="button" @click="drawing = false">Cancel</button>
      </div>
      <div v-else-if="task === 'coords'" class="pane task" data-testid="site-coords">
        <h2>Site from coordinates</h2>
        <p>
          The site's bounds in WGS84 decimal degrees (as the cursor readout shows them). The box is
          previewed on the map.
        </p>
        <div class="box-fields">
          <label class="n"
            >North (lat)<input v-model="box.north" type="text" inputmode="decimal"
          /></label>
          <label class="w"
            >West (lon)<input v-model="box.west" type="text" inputmode="decimal"
          /></label>
          <label class="e"
            >East (lon)<input v-model="box.east" type="text" inputmode="decimal"
          /></label>
          <label class="s"
            >South (lat)<input v-model="box.south" type="text" inputmode="decimal"
          /></label>
        </div>
        <p v-if="boxProblem" class="error-text" role="alert">{{ boxProblem }}</p>
        <div class="actions">
          <button type="button" class="primary" :disabled="!!boxProblem" @click="siteFromBox">
            <MapIcon name="plus" /> Make site
          </button>
          <button type="button" :disabled="!!boxProblem" @click="zoomToBox">
            <MapIcon name="fit" /> Zoom to it
          </button>
          <button type="button" @click="enteringBox = false">Cancel</button>
        </div>
      </div>
      <div v-else-if="task === 'tiles'" class="pane task" data-testid="pick-tiles">
        <h2>Site from tiles</h2>
        <p>Click tiles on the map to add or remove them. They must be of one survey and touch.</p>
        <p v-if="pickedTiles.length">
          <strong>{{ pickedTiles.length }}</strong>
          {{ pickedTiles.length === 1 ? 'tile' : 'tiles' }}: {{ pickedNames.join(', ') }}
        </p>
        <p v-if="pickError" class="error-text" role="alert">{{ pickError }}</p>
        <div class="actions">
          <button
            type="button"
            class="primary"
            :disabled="!pickedTiles.length"
            @click="siteFromPickedTiles"
          >
            <MapIcon name="plus" /> Make site
          </button>
          <button type="button" @click="stopPickingTiles">Cancel</button>
        </div>
      </div>
      <div v-else-if="task === 'annotate'" class="pane task">
        <h2>Add an annotation</h2>
        <p>Click the map where the annotation goes.</p>
        <button type="button" @click="annotating = false">Cancel</button>
      </div>

      <template v-if="!task">
        <!-- One project -->
        <div v-if="view === 'project' && workspace.loaded.value && !open" class="pane">
          <button type="button" class="back" @click="navigate(null)">
            <AppIcon name="back" /> All projects
          </button>
          <h1>Project not found</h1>
          <p class="muted">It was deleted, or the link is wrong.</p>
        </div>
        <div v-else-if="view === 'project'" class="pane project">
          <button type="button" class="back" @click="navigate(null)">
            <AppIcon name="back" /> All projects
          </button>
          <header class="project-head">
            <span class="swatch big" :style="{ background: open?.color }" />
            <h1 :title="projectId">{{ open?.project.name ?? 'Project' }}</h1>
          </header>
          <dl v-if="open" class="info">
            <dt>Tiles</dt>
            <dd>{{ open.project.tileCount }} · {{ open.project.layers?.length ?? 1 }} surveys</dd>
            <dt>CRS</dt>
            <dd>{{ open.project.crs ?? '—' }}</dd>
            <template v-if="open.project.stats">
              <dt>Points</dt>
              <dd>
                {{ formatPointCount(open.project.stats.pointCount) }} ·
                {{ formatArea(open.project.stats.areaKm2) }}
              </dd>
            </template>
            <dt>Sites</dt>
            <dd>{{ sitesReady }} ready / {{ sites.length }}</dd>
            <dt>Created</dt>
            <dd>{{ formatDate(open.project.createdAt) }} by {{ open.project.createdBy }}</dd>
            <dt>Editing</dt>
            <dd>
              <template v-if="editing && lock.state.value === 'held'">You</template>
              <template v-else-if="open.project.lock">{{ open.project.lock.heldBy }}</template>
              <template v-else>Nobody</template>
            </dd>
          </dl>
          <div v-if="othersHere.length" class="here-now">
            <span class="here-label">Here now:</span>
            <span
              v-for="person in othersHere"
              :key="person.username"
              class="here-person"
              :class="{ editing: !!editingIn(person, projectId) }"
              :title="doing(person)"
            >
              {{ person.username }}
              <small>{{
                editingIn(person, projectId)
                  ? 'editing'
                  : person.place?.view === '3d'
                    ? `3D · ${person.place.siteName ?? ''}`
                    : person.role
              }}</small>
            </span>
          </div>
          <p v-if="otherEditor && !editing" class="other-editing" role="status">
            <strong>{{ otherEditor.username }}</strong> is editing this project ({{
              ago(otherEditor.since)
            }}). You can look; wait for them to press Done editing before changing it.
          </p>
          <NoteBox
            v-if="open"
            :note="open.project.note"
            :can-edit="canEdit"
            :editor="auth.isEditor.value"
            :save="saveProjectNote"
          />
          <div class="actions">
            <button type="button" @click="fmap?.fitToData()"><MapIcon name="fit" /> Zoom</button>
            <button
              v-if="auth.isEditor.value"
              type="button"
              data-testid="edit-project"
              :class="editing ? 'editing' : 'primary'"
              :aria-pressed="editing"
              @click="toggleEdit"
            >
              <MapIcon :name="editing ? 'check' : 'pencil'" />
              {{ editing ? 'Done editing' : 'Edit' }}
            </button>
            <span v-if="editing && lock.state.value === 'acquiring'" class="muted"
              >Taking the lock…</span
            >
          </div>
          <div v-if="auth.isEditor.value" class="actions tools" :class="{ off: !canEdit }">
            <button
              type="button"
              data-testid="add-tiles"
              :disabled="!canEdit"
              :title="
                canEdit ? 'Inspect a folder, then upload into this project' : 'Press Edit first'
              "
              @click="startInspect('folder', projectId)"
            >
              <AppIcon name="upload" /> Add tiles
            </button>
            <button
              type="button"
              data-testid="draw-site"
              :disabled="!canEdit"
              :title="canEdit ? 'Click two opposite corners on the map' : 'Press Edit first'"
              @click="startDrawing"
            >
              <MapIcon name="rect" /> Draw site
            </button>
            <button
              type="button"
              data-testid="tiles-site"
              :disabled="!canEdit || !tiles.length"
              :title="
                canEdit ? 'Pick tiles on the map and make one site of them' : 'Press Edit first'
              "
              @click="startPickingTiles"
            >
              <MapIcon name="grid" /> Site from tiles
            </button>
            <button
              type="button"
              data-testid="coords-site"
              :disabled="!canEdit"
              :title="
                canEdit
                  ? 'Type the bounds of the site in latitude and longitude'
                  : 'Press Edit first'
              "
              @click="startEnteringBox"
            >
              <MapIcon name="focus" /> Site from coordinates
            </button>
            <span v-if="!canEdit" class="muted">Press Edit to use these.</span>
          </div>
          <p v-if="tiles.length" class="muted hint">
            Annotations are added in a site's 3D view, where their height is picked too.
          </p>
          <details v-if="auth.isEditor.value && open" class="manage-project">
            <summary>Manage project</summary>
            <ProjectManage
              :entry="open"
              :holds-lock="canEdit"
              @changed="workspace.reload()"
              @deleted="onProjectDeleted"
            />
          </details>

          <MapSidePanel
            v-model:tab="projectTab"
            embedded
            :tabs="['tiles', 'sites', 'annotations', 'exports']"
            :extra-counts="{ exports: projectExports.length }"
            :groups="layerState.groups.value"
            :active-id="layerState.activeId.value"
            :notice="layerState.notice.value"
            :sites="sites"
            :readonly="!canEdit"
            :highlight-id="highlightId"
            :loaded="loaded"
            :annotation-count="annotations.items.value.length"
            @focus="fmap?.focusFeature($event)"
            @select-layer="selectLayer"
            @open="open3d(projectId, $event)"
            @rename="askRename"
            @remove="askDelete"
            :tile-site="canEdit ? 'on' : auth.isEditor.value ? 'disabled' : 'off'"
            @tile-site="siteFromTile"
            @copy-site="copySite"
            @remove-tile="askDeleteTile"
            @hover="highlightId = $event"
          >
            <template #annotations>
              <AnnotationPanel
                :store="annotations"
                :project-id="projectId"
                :readonly="!canEdit"
                :site-names="siteNames"
              />
            </template>
            <template #exports>
              <ExportsPanel
                :exports="projectExports"
                :selected-id="selectedExportId"
                :can-delete="auth.isEditor.value"
                :editing-id="canEdit ? projectId : null"
                :live-projects="liveProjects"
                @show="showExport"
                @changed="workspace.reload()"
              />
            </template>
          </MapSidePanel>
        </div>

        <!-- Every export -->
        <div v-else-if="view === 'exports'" class="pane">
          <button type="button" class="back" @click="navigate(null)">
            <AppIcon name="back" /> All projects
          </button>
          <h1>Exports</h1>
          <ExportsPanel
            :exports="workspace.visibleExports.value"
            :selected-id="selectedExportId"
            :live-projects="liveProjects"
            :can-delete="auth.isEditor.value"
            :editing-id="null"
            @show="showExport"
            @changed="workspace.reload()"
          />
        </div>

        <!-- Home: every project -->
        <div v-else class="pane">
          <input
            v-model="search"
            class="search"
            type="search"
            placeholder="Search projects, sites, tiles, annotations, exports"
            aria-label="Search"
          />
          <ul v-if="search.trim().length >= 2" class="hits" aria-label="Search results">
            <li v-for="(hit, i) in hits" :key="i">
              <button type="button" @click="pickHit(hit)">
                <span>{{ hit.label }}</span
                ><small>{{ hit.detail }}</small>
              </button>
            </li>
            <li v-if="!hits.length" class="muted">Nothing found.</li>
          </ul>
          <template v-else>
            <fieldset class="toggles">
              <legend>Show on the map</legend>
              <label><input v-model="show.tiles" type="checkbox" /> Tiles</label>
              <label><input v-model="show.sites" type="checkbox" /> Sites</label>
              <label><input v-model="show.annotations" type="checkbox" /> Annotations</label>
              <label><input v-model="show.exports" type="checkbox" /> Export extents</label>
            </fieldset>
            <h2>Projects</h2>
            <ProjectsPanel
              :workspace="workspace"
              :can-manage="auth.isEditor.value"
              :editing-id="canEdit ? projectId : null"
              @open="navigate($event)"
              @zoom="fit(projectBounds($event))"
              @deleted="workspace.reload()"
            />
            <div class="home-actions">
              <button type="button" @click="navigate(null, undefined, { view: 'exports' })">
                <AppIcon name="download" /> Exports ({{ workspace.visibleExports.value.length }})
              </button>
            </div>
            <section class="new-data">
              <h2>{{ auth.isEditor.value ? 'New project from files' : 'Inspect files' }}</h2>
              <p class="muted">
                See where LAS/LAZ files lie before uploading: only their headers are read.
              </p>
              <div class="actions">
                <button type="button" class="primary" @click="startInspect('folder', null)">
                  <MapIcon name="folder" /> Folder
                </button>
                <button type="button" @click="startInspect('files', null)">
                  <MapIcon name="files" /> Files
                </button>
              </div>
            </section>
          </template>
        </div>
      </template>
    </aside>

    <template v-if="canEdit">
      <SiteNameDialog
        v-if="nameDialog"
        :title="nameDialog.mode === 'create' ? 'Name the new site' : 'Rename site'"
        :confirm-label="nameDialog.mode === 'create' ? 'Create site' : 'Rename'"
        :initial-name="
          nameDialog.mode === 'create'
            ? (pendingName ?? `Site ${sites.length + 1}`)
            : nameDialog.site.name
        "
        :area-km2="nameDialog.mode === 'create' ? pendingArea : null"
        :busy="nameBusy"
        :error="nameError"
        @submit="submitName"
        @close="closeNameDialog"
      />
      <ConfirmDialog
        v-if="deleteTarget"
        title="Delete site"
        confirm-label="Delete site"
        :busy="deleteBusy"
        :error="deleteError"
        @confirm="confirmDelete"
        @close="deleteTarget = null"
      >
        Delete “{{ deleteTarget.name }}”? Its footprint and working data are removed. This cannot be
        undone.
      </ConfirmDialog>
      <ConfirmDialog
        v-if="tileToDelete"
        title="Delete tile"
        confirm-label="Delete tile"
        :busy="tileBusy"
        :error="tileError"
        @confirm="confirmDeleteTile"
        @close="tileToDelete = null"
      >
        Delete “{{ tileToDelete.name }}” from the project? Its file is removed from the server.
        Sites built from it need a rebuild, which leaves its points out. This cannot be undone.
      </ConfirmDialog>
    </template>
  </section>
</template>

<style scoped>
.home {
  display: flex;
  height: 100%;
  min-height: 0;
}
.map-stage {
  position: relative;
  z-index: 0;
  flex: 1;
  min-width: 0;
  isolation: isolate;
}
.map-controls {
  position: absolute;
  top: var(--space-3);
  right: var(--space-3);
  z-index: 900;
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: var(--space-2);
}
.map-controls > * {
  box-shadow: 0 2px 10px rgb(0 0 0 / 40%);
}
.panel-toggle[aria-expanded='true'] {
  border-color: var(--color-accent);
  color: var(--color-accent);
}
.map-stage.hide-tile-labels :deep(.lz-tile-label),
.map-stage.hide-ann-labels :deep(.ann-name) {
  display: none;
}
.label-toggles {
  display: inline-flex;
}
.label-toggles button {
  border-radius: 0;
}
.label-toggles button:first-child {
  border-radius: var(--radius) 0 0 var(--radius);
}
.label-toggles button:last-child {
  margin-left: -1px;
  border-radius: 0 var(--radius) var(--radius) 0;
}
.compass {
  position: absolute;
  top: 88px;
  left: 10px;
  z-index: 900;
  display: grid;
  place-items: center;
  width: 2.75rem;
  height: 2.75rem;
  min-height: 0;
  padding: 0;
  border: 2px solid rgb(0 0 0 / 30%);
  border-radius: 50%;
  background: rgb(20 26 33 / 88%);
  box-shadow: 0 2px 8px rgb(0 0 0 / 45%);
}
.compass svg {
  width: 2.25rem;
  height: 2.25rem;
  transition: transform 0.1s linear;
}
.compass.turned {
  border-color: var(--color-accent);
}
.cursor-coords {
  position: absolute;
  right: var(--space-3);
  bottom: 24px;
  z-index: 900;
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  margin: 0;
  padding: 2px var(--space-2);
  border-radius: var(--radius-sm);
  background: var(--color-overlay);
  font: 12px var(--font-mono);
  font-variant-numeric: tabular-nums;
  pointer-events: none;
  backdrop-filter: blur(6px);
}
.cursor-coords small {
  color: var(--color-text-muted);
}
.legend {
  position: absolute;
  left: var(--space-3);
  bottom: var(--space-5);
  z-index: 900;
  max-width: 16rem;
  margin: 0;
  padding: var(--space-2) var(--space-3);
  list-style: none;
  border-radius: var(--radius);
  background: var(--color-overlay);
  font-size: var(--text-xs);
  backdrop-filter: blur(6px);
}
.legend li {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.legend li.open {
  font-weight: 700;
}
.swatch {
  flex: none;
  width: 10px;
  height: 10px;
  border-radius: 2px;
}
.swatch.big {
  width: 16px;
  height: 16px;
  border-radius: 4px;
}
.home-panel {
  position: relative;
  display: flex;
  flex: none;
  flex-direction: column;
  width: var(--panel-w);
  min-height: 0;
  border-left: 1px solid var(--color-border);
  background: var(--color-surface);
}
.home-panel.closed {
  display: none;
}
.pane {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  flex: 1;
  min-height: 0;
  padding: var(--space-3);
  overflow-y: auto;
}
.pane.project {
  padding-bottom: 0;
}
.pane h1 {
  font-size: var(--text-lg);
  margin: 0;
}
.pane h2 {
  margin: var(--space-2) 0 0;
  font-size: var(--text-xs);
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--color-text-muted);
}
.task h2 {
  font-size: var(--text-lg);
  text-transform: none;
  letter-spacing: 0;
  color: var(--color-text);
}
.back {
  align-self: flex-start;
}
.project-head {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
}
.project-head h1 {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.info {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 2px var(--space-3);
  margin: 0;
  font-size: var(--text-sm);
}
.info dt {
  color: var(--color-text-muted);
}
.info dd {
  margin: 0;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}
.tools {
  padding: var(--space-2);
  border: 1px solid var(--color-warning);
  border-radius: var(--radius);
}
.box-fields {
  display: grid;
  grid-template-areas: '. n .' 'w . e' '. s .';
  grid-template-columns: 1fr 1fr 1fr;
  gap: var(--space-2);
}
.box-fields .n {
  grid-area: n;
}
.box-fields .w {
  grid-area: w;
}
.box-fields .e {
  grid-area: e;
}
.box-fields .s {
  grid-area: s;
}
.box-fields input {
  min-width: 0;
  width: 100%;
}
.box-fields label {
  display: grid;
  gap: 2px;
  font-size: var(--text-sm);
  color: var(--color-text-muted);
}
.box-fields input {
  font-family: var(--font-mono);
}
.task .check {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}
.error-text {
  color: var(--color-danger);
}
.tools.off {
  border-color: var(--color-border);
}
.editing,
.editing:hover {
  border-color: var(--color-warning);
  background: rgb(227 179 65 / 15%);
  color: var(--color-warning);
}
.hint {
  margin: 0;
}
.here-now {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
  font-size: var(--text-sm);
}
.here-label {
  color: var(--color-text-muted);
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
.manage-project summary {
  cursor: pointer;
  color: var(--color-text-muted);
  font-size: var(--text-sm);
  margin-bottom: var(--space-2);
}
.project :deep(.side-panel) {
  min-height: 20rem;
}
.search {
  width: 100%;
}
.hits {
  list-style: none;
  margin: 0;
  padding: 0;
}
.hits button {
  width: 100%;
  height: auto;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 0;
  padding: var(--space-1) var(--space-2);
  border: 0;
  background: none;
  text-align: left;
  white-space: normal;
}
.hits button span {
  min-width: 0;
  overflow-wrap: anywhere;
}
.hits small {
  color: var(--color-text-muted);
  overflow-wrap: anywhere;
}
.hits li:nth-child(even) {
  background: var(--color-row-alt);
}
.toggles {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 2px var(--space-2);
  border: 0;
  padding: 0;
  margin: 0;
  font-size: var(--text-sm);
}
.toggles legend {
  font-size: var(--text-xs);
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--color-text-muted);
  margin-bottom: 4px;
}
.home-actions {
  display: flex;
  gap: var(--space-2);
}
.new-data {
  display: grid;
  gap: var(--space-2);
  margin-top: var(--space-2);
  padding-top: var(--space-2);
  border-top: 1px solid var(--color-border);
}
.new-data p {
  margin: 0;
}
.chip {
  position: absolute;
  top: var(--space-3);
  left: 50%;
  z-index: 800;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  background: var(--color-overlay);
  color: var(--color-text);
  font-size: var(--text-sm);
  transform: translateX(-50%);
}
.chip.success {
  border-color: var(--color-success);
}
.chip.danger {
  border-color: var(--color-danger);
  color: var(--color-danger);
}
.small {
  min-height: 1.5rem;
  padding: 0 var(--space-2);
}
.muted {
  color: var(--color-text-muted);
  font-size: var(--text-sm);
}
@media (max-width: 899px) {
  .home {
    flex-direction: column;
  }
  .home-panel {
    width: auto;
    max-height: 50%;
    border-left: 0;
    border-top: 1px solid var(--color-border);
  }
  .map-controls {
    left: 56px;
  }
}
</style>

<style>
.lz-popup .leaflet-popup-content {
  margin: 10px 12px;
}
.lz-pop {
  display: grid;
  gap: 8px;
  max-height: 360px;
  overflow-y: auto;
  min-width: 13rem;
}
.lz-pop-entry {
  display: grid;
  gap: 2px;
}
.lz-pop-entry + .lz-pop-entry {
  padding-top: 8px;
  border-top: 1px solid rgb(127 127 127 / 30%);
}
.lz-pop-entry strong {
  display: flex;
  align-items: center;
  gap: 6px;
  word-break: break-all;
}
.lz-pop-swatch {
  flex: none;
  width: 10px;
  height: 10px;
  border-radius: 2px;
}
.lz-pop-actions {
  display: flex;
  gap: 6px;
  margin-top: 4px;
}
</style>
