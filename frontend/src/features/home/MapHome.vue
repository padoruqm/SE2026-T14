<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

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
import { useFootprints } from '@/features/map/useFootprints'
import NoteBox from '@/features/people/NoteBox.vue'
import { ago, doing, editingIn, usePeople } from '@/features/people/usePresence'
import { updateProject } from '@/features/projects/api'
import { editingProject } from '@/features/projects/editing'
import LockBanner from '@/features/projects/LockBanner.vue'
import { useProjectLock } from '@/features/projects/useProjectLock'
import AppIcon from '@/shared/AppIcon.vue'

import InspectPanel from './InspectPanel.vue'
import { ringContains, ringToLatLngs } from './mapStyle'
import OverviewLayer from './OverviewLayer.vue'
import ProjectManage from './ProjectManage.vue'
import ProjectsPanel from './ProjectsPanel.vue'
import { useWorkspace } from './useWorkspace'

/**
 * The map of the app. The map on the left only shows; everything to read or do is in the panel
 * on the right. The URL says what to look at (`?project=<id>`, plus what to bring into view,
 * kept in memory: a tile); the role and Edit (the lock) say which tools work.
 */
const route = useRoute()
const router = useRouter()
const auth = useAuth()
const api = createHttpMapApi()
const workspace = useWorkspace()

const query = (key: string) => (typeof route.query[key] === 'string' ? route.query[key] : '')
const projectId = computed(() => query('project'))
// What to bring into view, in the URL (`&focus=tile:<id>`): each Show is a history entry, so
// Back returns to the previous focus, and a shared link (even through the login page) opens on
// it. Showing the same thing again re-applies it in place.
const focus = computed(() => query('focus'))
const focusAgain = ref(0)
// Every arrival of a focus (a Show, Back, a link) applies it, even one seen before.
watch(
  () => route.fullPath,
  () => (focusAgain.value += 1),
)
const open = computed(() => workspace.find(projectId.value))
const view = computed(() => (projectId.value ? 'project' : 'home'))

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

// ---- editing: one project at a time, only after Edit (looking never takes the lock) ----
const editingId = editingProject
watch(projectId, (id) => {
  // Only while on the map: leaving the map for another page keeps editing on.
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
const { collection, loaded, loading, error, reload } = useFootprints(
  api,
  () => projectId.value,
  (id) => workspace.projects.value.find((p) => p.project.id === id)?.features ?? null,
)
const layerState = useLayers(collection)

// ---- map and panel ----
const fmap = useTemplateRef('fmap')
const inspect = useTemplateRef('inspect')
const leaflet = computed<L.Map | null>(() => fmap.value?.leafletMap ?? null)
// Imagery first; the choice is remembered per browser.
const BASE_KEY = 'pce.map.base'
const baseLayer = ref<BaseLayerId>(localStorage.getItem(BASE_KEY) === 'osm' ? 'osm' : 'esri')
watch(baseLayer, (id) => localStorage.setItem(BASE_KEY, id))
const panelOpen = ref(true)
const projectTab = ref<MapPanelTab>('tiles')
const highlightId = ref<string | null>(null)
const show = reactive({ tiles: true })

// With a project open, the map shows that project only.
const shownProjects = computed(() =>
  projectId.value
    ? workspace.projects.value.filter((p) => p.project.id === projectId.value)
    : workspace.projects.value.filter((p) => workspace.isVisible(p.project.id)),
)
const overviewProjects = computed(() => (projectId.value ? [] : shownProjects.value))
const legend = shownProjects

function fit(bounds: L.LatLngBounds | null | undefined): void {
  if (bounds?.isValid()) leaflet.value?.fitBounds(bounds, { padding: [30, 30], maxZoom: 17 })
}
function projectBounds(id: string): L.LatLngBounds {
  const bounds = L.latLngBounds([])
  for (const f of workspace.find(id)?.features ?? []) {
    if (f.properties.kind === 'tile')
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
    button.onclick = () => {
      leaflet.value?.closePopup()
      action.run()
    }
    row.append(button)
  }
  entry.append(row)
  return entry
}

function onMapClick(event: L.LeafletMouseEvent): void {
  if (inspectActive.value) return
  const { lat, lng } = event.latlng
  const inside = (ring: readonly (readonly number[])[] | undefined) =>
    !!ring && ringContains(ring, lng, lat)
  const entries: HTMLElement[] = []
  const shown = shownProjects.value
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
          [{ label: 'Show in list', run: () => navigate(projectId.value, `tile:${t.id}`) }],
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
        [`Project · ${p.project.tileCount} tiles`],
        [{ label: 'Go to project', run: () => navigate(p.project.id), primary: true }],
        p.color,
      ),
    )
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
// Labels can be hidden without hiding what they name (tile outlines).
const labels = reactive(
  JSON.parse(localStorage.getItem('pce.map.labels') ?? 'null') ?? {
    tiles: true,
  },
) as { tiles: boolean }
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
  if (kind === 'tile') {
    if (!loaded.value) return
    fittedProject = projectId.value
    projectTab.value = 'tiles'
    highlightId.value = id
    setTimeout(() => fmap.value?.focusFeature(id))
  }
  appliedFocus = key
}
watch([focus, focusAgain, projectId, loaded, () => workspace.loaded.value, leaflet], applyFocus)
// `?tab=` from a link.
watch(
  () => query('tab'),
  (tab) => {
    if (tab === 'tiles') projectTab.value = tab as MapPanelTab
  },
  { immediate: true },
)
watch(projectId, () => {
  if (!focus.value && !query('tab')) projectTab.value = 'tiles'
})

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
  for (const { project, features } of workspace.projects.value) {
    if (project.name.toLowerCase().includes(q))
      out.push({ label: project.name, detail: 'Project', project: project.id })
    for (const f of features) {
      const p = f.properties
      if (p.kind === 'tile' && p.name.toLowerCase().includes(q))
        out.push({
          label: p.name,
          detail: `Tile · ${project.name}`,
          project: project.id,
          focus: `tile:${p.id}`,
        })
    }
  }
  return out.slice(0, 40)
})
function pickHit(hit: Hit): void {
  search.value = ''
  navigate(hit.project, hit.focus)
}

// ---- tasks: while one runs, the panel shows only it ----
const inspectActive = ref(false)
const inspectTarget = ref<string | null>(null)
const task = computed(() => (inspectActive.value ? 'inspect' : null))
function startInspect(kind: 'folder' | 'files', target: string | null): void {
  inspectTarget.value = target
  inspect.value?.choose(kind)
}

const notice = ref<string | null>(null)
async function refresh(): Promise<void> {
  await Promise.all([reload(), workspace.reload()])
}
function selectLayer(layerId: string): void {
  layerState.select(layerId)
  fmap.value?.fitToLayer(layerId)
}
// Who else is in this project now, and whether someone else holds its lock.
const { inProject } = usePeople()
const othersHere = computed(() => inProject(projectId.value))
// One person can hold several projects' locks: look for this project's.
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

// Removing a tile: its file goes.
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
const formatDate = (iso: string | undefined) =>
  iso ? new Date(iso).toLocaleDateString(undefined, { dateStyle: 'medium' }) : '—'
async function onUploaded(id: string): Promise<void> {
  await workspace.reload()
  if (id === projectId.value) await reload()
  else navigate(id)
  projectTab.value = 'tiles'
}

let noticeTimer: ReturnType<typeof setTimeout> | undefined
watch(notice, (message) => {
  clearTimeout(noticeTimer)
  if (message) noticeTimer = setTimeout(() => (notice.value = null), 4000)
})
onMounted(() => {
  void workspace.reload()
})
onBeforeUnmount(() => {
  leaflet.value?.off('click', onMapClick)
  clearTimeout(noticeTimer)
})
</script>

<template>
  <section class="home">
    <div class="map-stage" :class="{ 'hide-tile-labels': !labels.tiles }">
      <FootprintMap
        ref="fmap"
        :collection="collection"
        :base-layer="baseLayer"
        :highlight-id="highlightId"
        :active-layer-id="layerState.activeId.value"
        :project-crs="layerState.projectCrs.value"
        :tile-color="open?.color ?? null"
        @hover="highlightId = $event"
      />
      <OverviewLayer :map="leaflet" :projects="overviewProjects" :show="show" />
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

    <aside id="home-panel" class="home-panel" :class="{ closed: !panelOpen }">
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
            <dd>
              {{ open.project.tileCount }} · {{ layerState.groups.value.length || 1 }} surveys
            </dd>
            <dt>CRS</dt>
            <dd>{{ open.project.crs ?? '—' }}</dd>
            <template v-if="open.project.stats">
              <dt>Points</dt>
              <dd>
                {{ formatPointCount(open.project.stats.pointCount) }} ·
                {{ formatArea(open.project.stats.areaKm2) }}
              </dd>
            </template>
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
            <span v-if="!canEdit" class="muted">Press Edit to use these.</span>
          </div>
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
            :tabs="['tiles']"
            :groups="layerState.groups.value"
            :active-id="layerState.activeId.value"
            :notice="layerState.notice.value"
            :readonly="!canEdit"
            :highlight-id="highlightId"
            :loaded="loaded"
            @focus="fmap?.focusFeature($event)"
            @select-layer="selectLayer"
            :tile-site="canEdit ? 'on' : auth.isEditor.value ? 'disabled' : 'off'"
            @remove-tile="askDeleteTile"
            @hover="highlightId = $event"
          />
        </div>

        <!-- Home: every project -->
        <div v-else class="pane">
          <input
            v-model="search"
            class="search"
            type="search"
            placeholder="Search projects and tiles"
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
      <ConfirmDialog
        v-if="tileToDelete"
        title="Delete tile"
        confirm-label="Delete tile"
        :busy="tileBusy"
        :error="tileError"
        @confirm="confirmDeleteTile"
        @close="tileToDelete = null"
      >
        Delete “{{ tileToDelete.name }}” from the project? Its file is removed from the server. This
        cannot be undone.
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
.map-stage.hide-tile-labels :deep(.lz-tile-label) {
  display: none;
}
.label-toggles {
  display: inline-flex;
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
.tools.off {
  border-color: var(--color-border);
}
.editing,
.editing:hover {
  border-color: var(--color-warning);
  background: rgb(227 179 65 / 15%);
  color: var(--color-warning);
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
