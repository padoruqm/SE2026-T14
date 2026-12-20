<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, useTemplateRef, watch } from 'vue'

import { createHttpMapApi } from '@/features/map/api'
import { formatArea, formatBytes, formatPointCount } from '@/features/map/format'
import { describeCrs } from '@/features/map/layers'
import L from '@/features/map/leaflet'
import { acquireLock, createProject, releaseLock } from '@/features/projects/api'
import { describeApiError } from '@/shared/apiErrors'

import { displayName, inspectFiles, type Inspection } from './inspect'
import { PENDING_COLOR, haloStyle, ringToLatLngs } from './mapStyle'
import type { WorkspaceProject } from './useWorkspace'

/**
 * Local files seen from their LAS headers only (a few KB each, nothing stored): their footprints
 * as dashed pink outlines grouped by survey, then the upload of the confirmed ones.
 */
const props = defineProps<{
  map: L.Map | null
  projects: WorkspaceProject[]
  canUpload: boolean
  /** Where the files go: an existing project (Add tiles, its lock is held) or null for a new one. */
  targetProjectId: string | null
}>()
const emit = defineEmits<{ uploaded: [projectId: string]; active: [boolean] }>()

const mapApi = createHttpMapApi()
const group = L.featureGroup()

const folderInput = useTemplateRef<HTMLInputElement>('folderInput')
const filesInput = useTemplateRef<HTMLInputElement>('filesInput')
const inspection = shallowRef<Inspection | null>(null)
const inspecting = ref(false)
const error = ref<string | null>(null)
const selected = ref<Set<number>>(new Set())

function choose(kind: 'folder' | 'files'): void {
  ;(kind === 'folder' ? folderInput : filesInput).value?.click()
}

async function onChoose(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const chosen = Array.from(input.files ?? [])
  input.value = ''
  if (!chosen.length) return
  inspecting.value = true
  error.value = null
  try {
    const result = await inspectFiles(chosen)
    inspection.value = result
    const defaults = result.layers.filter((l) => l.isDefault).flatMap((l) => l.fileIndexes)
    selected.value = new Set(
      defaults.length
        ? defaults
        : result.results.filter((r) => r.status === 'ok').map((r) => r.index),
    )
    draw()
    const bounds = group.getBounds()
    if (bounds.isValid()) props.map?.fitBounds(bounds, { padding: [30, 30], maxZoom: 17 })
  } catch (caught) {
    error.value = describeApiError(caught)
  } finally {
    inspecting.value = false
  }
}

function draw(): void {
  group.clearLayers()
  const current = inspection.value
  if (!current) return
  for (const r of current.results) {
    if (!r.footprint) continue
    const on = selected.value.has(r.index)
    const ring = ringToLatLngs(r.footprint)
    L.polygon(ring, haloStyle(on ? 2.6 : 1.4)).addTo(group)
    L.polygon(ring, {
      color: PENDING_COLOR,
      weight: on ? 2.6 : 1.4,
      opacity: on ? 1 : 0.55,
      dashArray: '8 5',
      fillColor: PENDING_COLOR,
      fillOpacity: on ? 0.08 : 0.02,
    })
      .bindTooltip(
        [
          displayName(current.files[r.index]!),
          `${r.layerLabel ?? ''} · ${describeCrs(r.crs)}`,
          `${formatPointCount(r.pointCount ?? 0)} points`,
          r.overlaps.length ? `overlaps ${r.overlaps.length} other file(s)` : '',
          on ? 'Click to leave out' : 'Click to include',
        ]
          .filter(Boolean)
          .join('<br>'),
        { sticky: true },
      )
      .on('click', () => toggleFile(r.index))
      .addTo(group)
  }
  group.bringToFront()
}
watch(selected, draw)
watch(
  () => props.map,
  (m) => m && group.addTo(m),
  { immediate: true },
)
watch([inspection, inspecting], ([value, reading]) => emit('active', value !== null || reading))
onBeforeUnmount(() => group.remove())

function toggleFile(index: number): void {
  const next = new Set(selected.value)
  if (next.has(index)) next.delete(index)
  else next.add(index)
  selected.value = next
}
function setLayer(fileIndexes: number[], on: boolean): void {
  const next = new Set(selected.value)
  for (const i of fileIndexes) {
    if (inspection.value?.results[i]?.status !== 'ok') continue
    if (on) next.add(i)
    else next.delete(i)
  }
  selected.value = next
}
const layerState = (fileIndexes: number[]) => {
  const n = fileIndexes.filter((i) => selected.value.has(i)).length
  return n === 0 ? 'none' : n === fileIndexes.length ? 'all' : 'some'
}
const okCount = computed(
  () => inspection.value?.results.filter((r) => r.status === 'ok').length ?? 0,
)
const problems = computed(() => inspection.value?.results.filter((r) => r.status !== 'ok') ?? [])
const selectedFiles = computed(() =>
  inspection.value
    ? [...selected.value].sort((a, b) => a - b).map((i) => inspection.value!.files[i]!)
    : [],
)
const selectedBytes = computed(() => selectedFiles.value.reduce((s, f) => s + f.size, 0))
const mixedCrs = computed(
  () => new Set([...selected.value].map((i) => inspection.value?.results[i]?.crs)).size > 1,
)

function discard(): void {
  inspection.value = null
  selected.value = new Set()
  error.value = null
  group.clearLayers()
}

// ---- upload the confirmed files into a new or an existing project ----
const newName = ref('')
watch(inspection, (current) => {
  const first = current?.files[0]
  const folder = first?.webkitRelativePath.split('/')[0]
  newName.value =
    folder ||
    (current?.files.length === 1 ? first!.name.replace(/\.(copc\.)?la[sz]$/i, '') : '') ||
    current?.layers.find((l) => l.isDefault)?.label ||
    ''
})
const targetName = computed(
  () => props.projects.find((p) => p.project.id === props.targetProjectId)?.project.name ?? '',
)
const uploading = ref(false)
const progress = ref({ done: 0, total: 0, current: '', failures: [] as string[] })

async function upload(): Promise<void> {
  const files = selectedFiles.value
  if (!files.length || !props.canUpload) return
  uploading.value = true
  error.value = null
  progress.value = { done: 0, total: files.length, current: '', failures: [] }
  let projectId = props.targetProjectId ?? 'new'
  // Adding tiles happens while editing (the page holds the lock); a new project is locked here.
  let tookLock = false
  try {
    if (projectId === 'new') {
      const name = newName.value.trim()
      if (!name) {
        error.value = 'Give the new project a name.'
        return
      }
      projectId = (await createProject(name)).id
    }
    if (projectId !== props.targetProjectId) {
      await acquireLock(projectId)
      tookLock = true
    }
    for (const file of files) {
      progress.value.current = displayName(file)
      try {
        await mapApi.uploadTile(projectId, file)
      } catch (caught) {
        progress.value.failures.push(`${file.name}: ${describeApiError(caught)}`)
      }
      progress.value.done += 1
    }
    if (!progress.value.failures.length) discard()
    emit('uploaded', projectId)
  } catch (caught) {
    error.value = describeApiError(caught)
  } finally {
    if (tookLock) void releaseLock(projectId).catch(() => {})
    uploading.value = false
  }
}

defineExpose({ choose })
</script>

<template>
  <div class="inspect">
    <input
      ref="folderInput"
      type="file"
      webkitdirectory
      multiple
      hidden
      data-testid="inspect-folder"
      @change="onChoose"
    />
    <input ref="filesInput" type="file" multiple accept=".las,.laz" hidden @change="onChoose" />
    <h2 class="title">
      {{ targetProjectId ? `Add tiles to ${targetName}` : 'New project from files' }}
    </h2>
    <p v-if="inspecting" class="muted">Reading the file headers…</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p class="muted">
      Only the start of each LAS/LAZ file was read (a few KB) for its footprint, survey and CRS.
      Nothing is uploaded until you press Upload.
    </p>

    <template v-if="inspection">
      <p class="summary">
        {{ okCount }} point cloud files, {{ inspection.layers.length }}
        {{ inspection.layers.length === 1 ? 'survey' : 'surveys' }}
        <span v-if="inspection.skipped"> · {{ inspection.skipped }} other files ignored</span>
      </p>
      <p v-if="inspection.layers.length > 1" class="notice">
        These files hold {{ inspection.layers.length }} surveys that overlap or differ in CRS. A
        site uses one survey; keep the one you need selected.
      </p>
      <div v-for="layer in inspection.layers" :key="layer.id" class="layer">
        <label class="layer-head">
          <input
            type="checkbox"
            :checked="layerState(layer.fileIndexes) === 'all'"
            :indeterminate="layerState(layer.fileIndexes) === 'some'"
            @change="setLayer(layer.fileIndexes, ($event.target as HTMLInputElement).checked)"
          />
          <strong>{{ layer.label }}</strong>
          <span v-if="layer.isDefault" class="chip">largest</span>
        </label>
        <small class="layer-meta">
          {{ layer.fileIndexes.length }} files · {{ formatPointCount(layer.pointCount) }} points ·
          {{ describeCrs(layer.crs) }} · {{ formatArea(layer.areaKm2) }}
        </small>
        <ul class="files">
          <li v-for="i in layer.fileIndexes" :key="i">
            <label>
              <input type="checkbox" :checked="selected.has(i)" @change="toggleFile(i)" />
              <span class="file-name">{{ inspection.files[i]!.name }}</span>
              <small>{{ formatBytes(inspection.files[i]!.size) }}</small>
            </label>
          </li>
        </ul>
      </div>
      <div v-if="problems.length" class="problems">
        <strong>Not usable ({{ problems.length }})</strong>
        <ul>
          <li v-for="r in problems" :key="r.index">{{ r.name }}: {{ r.error }}</li>
        </ul>
      </div>

      <div class="confirm">
        <p>
          <strong>{{ selectedFiles.length }}</strong> files selected ·
          {{ formatBytes(selectedBytes) }}
          <span v-if="mixedCrs" class="warn"> · mixed CRS: they will become separate surveys</span>
        </p>
        <template v-if="canUpload">
          <label v-if="!targetProjectId" class="field">
            Project name
            <input v-model="newName" type="text" maxlength="120" :disabled="uploading" />
          </label>
          <div class="actions">
            <button
              type="button"
              class="primary"
              :disabled="uploading || !selectedFiles.length"
              @click="upload"
            >
              Upload {{ selectedFiles.length }} files
            </button>
            <button type="button" :disabled="uploading" @click="discard">Discard</button>
          </div>
          <div v-if="uploading || progress.failures.length" class="progress">
            <progress :max="progress.total" :value="progress.done" />
            <small>{{ progress.done }} / {{ progress.total }} {{ progress.current }}</small>
            <ul v-if="progress.failures.length" class="error">
              <li v-for="f in progress.failures" :key="f">{{ f }}</li>
            </ul>
          </div>
        </template>
        <template v-else>
          <p class="muted">Only editors can upload.</p>
          <button type="button" @click="discard">Discard</button>
        </template>
      </div>
    </template>
  </div>
</template>

<style scoped>
.inspect {
  display: grid;
  gap: 8px;
}
.title {
  margin: 0;
  font-size: var(--text-md, 1rem);
}
.files,
.problems ul {
  list-style: none;
  padding: 0;
  margin: 0;
}
.layer {
  border: 1px solid var(--color-border);
  border-radius: 6px;
  padding: 8px;
}
.layer-head {
  display: flex;
  gap: 6px;
  align-items: center;
}
.layer-meta {
  display: block;
  opacity: 0.75;
  margin: 2px 0 6px 22px;
}
.files label {
  display: grid;
  grid-template-columns: auto 1fr auto;
  gap: 6px;
  font-size: 0.82rem;
  padding: 2px 0 2px 16px;
}
.file-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-family: var(--font-mono, monospace);
}
.chip {
  font-size: 0.7rem;
  border: 1px solid currentColor;
  border-radius: 10px;
  padding: 0 6px;
  opacity: 0.8;
}
.notice {
  border: 1px solid #b08a2a;
  border-radius: 6px;
  padding: 6px 8px;
  font-size: 0.85rem;
  margin: 0;
}
.summary {
  margin: 0;
}
.problems {
  font-size: 0.82rem;
}
.confirm {
  border-top: 1px solid var(--color-border);
  padding-top: 8px;
  display: grid;
  gap: 8px;
}
.confirm p {
  margin: 0;
}
.field {
  display: grid;
  gap: 4px;
  font-size: 0.85rem;
}
.actions {
  display: flex;
  gap: 8px;
}
.progress progress {
  width: 100%;
}
.muted {
  opacity: 0.7;
  margin: 0;
}
.error {
  color: var(--color-danger, #ff7b72);
}
.warn {
  color: #f2c94c;
}
</style>
