<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { describeOp, formatClassList, parseRecipe } from '@/features/editor-tools/recipe'
import {
  archiveHref,
  deleteExport,
  downloadHref,
  orphanReason,
  type ExportRecord,
} from '@/features/exports/api'
import ConfirmDialog from '@/features/map/ConfirmDialog.vue'
import { formatBytes, formatPointCount } from '@/features/map/format'
import { acquireLock, releaseLock } from '@/features/projects/api'
import AppIcon from '@/shared/AppIcon.vue'
import { describeApiError } from '@/shared/apiErrors'

/**
 * Exports, newest first: tick several to download them as one ZIP (or delete them); a row's
 * Show puts it on the map with its details.
 */
const props = defineProps<{
  exports: ExportRecord[]
  selectedId: string | null
  canDelete: boolean
  /** The project being edited: its lock is held already. */
  editingId: string | null
  /** Projects that still exist: an export of a deleted one needs no lock to go. */
  liveProjects?: ReadonlySet<string>
}>()
const emit = defineEmits<{ show: [id: string | null]; changed: [] }>()

const sorted = computed(() =>
  [...props.exports].sort((a, b) => b.createdAt.localeCompare(a.createdAt)),
)
const selected = computed(() => props.exports.find((e) => e.id === props.selectedId) ?? null)
const ops = computed(() =>
  selected.value ? parseRecipe(selected.value.recipe).ops.map(describeOp) : [],
)

const checked = ref<Set<string>>(new Set())
watch(
  () => props.exports,
  (list) => {
    const ids = new Set(list.map((e) => e.id))
    checked.value = new Set([...checked.value].filter((id) => ids.has(id)))
  },
)
const checkedList = computed(() => sorted.value.filter((e) => checked.value.has(e.id)))
const checkedBytes = computed(() => checkedList.value.reduce((s, e) => s + e.sizeBytes, 0))
const allState = computed(() =>
  checked.value.size === 0 ? 'none' : checked.value.size === props.exports.length ? 'all' : 'some',
)
function toggle(id: string): void {
  const next = new Set(checked.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  checked.value = next
}
function toggleAll(): void {
  checked.value = allState.value === 'all' ? new Set() : new Set(props.exports.map((e) => e.id))
}

const formatDate = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
/** Why an export stands alone: its site or project is gone (older servers: the project only). */
const orphanOf = (r: ExportRecord) =>
  orphanReason(r) ??
  (props.liveProjects && !props.liveProjects.has(r.projectId) ? 'Its project was deleted' : null)
const viewHref = (r: ExportRecord) => `/exports/${encodeURIComponent(r.id)}`
const open3d = (r: ExportRecord) =>
  `/projects/${encodeURIComponent(r.projectId)}/sites/${encodeURIComponent(r.siteId)}?focus=export:${encodeURIComponent(r.id)}`

/** Delete the export shown in the details: the same confirmation as for ticked ones. */
let ticksBefore: Set<string> | null = null
function deleteOne(record: ExportRecord): void {
  ticksBefore = checked.value
  checked.value = new Set([record.id])
  confirming.value = true
}
function closeConfirm(): void {
  confirming.value = false
  // Cancelled from the details: the ticks go back to what they were.
  if (ticksBefore) checked.value = ticksBefore
  ticksBefore = null
}

const confirming = ref(false)
const busy = ref(false)
const error = ref<string | null>(null)
async function deleteChecked(): Promise<void> {
  busy.value = true
  error.value = null
  const byProject = new Map<string, ExportRecord[]>()
  for (const r of checkedList.value)
    byProject.set(r.projectId, [...(byProject.get(r.projectId) ?? []), r])
  const failures: string[] = []
  // Deleting needs the project's lock: held already for the edited project, taken briefly else.
  for (const [projectId, records] of byProject) {
    const take =
      projectId !== props.editingId && (!props.liveProjects || props.liveProjects.has(projectId))
    try {
      if (take) await acquireLock(projectId)
      for (const r of records) {
        try {
          await deleteExport(r.id)
        } catch (caught) {
          failures.push(`${r.filename}: ${describeApiError(caught)}`)
        }
      }
    } catch (caught) {
      failures.push(`${records[0]!.projectName}: ${describeApiError(caught)}`)
    } finally {
      if (take) void releaseLock(projectId).catch(() => {})
    }
  }
  busy.value = false
  if (props.selectedId && checked.value.has(props.selectedId)) emit('show', null)
  if (failures.length) {
    error.value = failures.join('\n')
  } else {
    confirming.value = false
    // Deleted from the details: the other ticks stay.
    const kept = ticksBefore ? [...ticksBefore].filter((id) => !checked.value.has(id)) : []
    checked.value = new Set(kept)
    ticksBefore = null
  }
  emit('changed')
}
</script>

<template>
  <div class="exports">
    <section v-if="selected" class="details" data-testid="export-details">
      <strong class="name">{{ selected.filename }}</strong>
      <span>{{ selected.projectName }} / {{ selected.siteName }}</span>
      <span v-if="orphanOf(selected)" class="orphan" role="note" data-testid="export-orphan">
        <strong>Orphan export.</strong> {{ orphanOf(selected) }}: this file is all that is left of
        it, still here to view, download or delete.
      </span>
      <span>
        {{ formatPointCount(selected.pointCount) }} points · {{ formatBytes(selected.sizeBytes) }} ·
        {{ selected.format.toUpperCase() }} · {{ selected.crs ?? 'no CRS' }}
      </span>
      <span>
        Classes:
        {{ selected.classesKept ? formatClassList(selected.classesKept) || 'none' : 'all' }}
      </span>
      <span v-if="selected.layerLabel">Survey: {{ selected.layerLabel }}</span>
      <ul v-if="ops.length" class="ops">
        <li v-for="(op, i) in ops" :key="i">{{ op }}</li>
      </ul>
      <span v-if="selected.note" class="note">{{ selected.note }}</span>
      <span v-if="selected.extentSource === 'site'" class="muted">
        Extent copied from the site later; the site may have moved since.
      </span>
      <span class="muted">{{ formatDate(selected.createdAt) }} by {{ selected.createdBy }}</span>
      <div class="actions">
        <a class="button-link primary" :href="downloadHref(selected)" download>
          <AppIcon name="download" /> Download
        </a>
        <RouterLink
          class="button-link"
          :to="viewHref(selected)"
          title="The export's own file, read-only"
        >
          <AppIcon name="cube" /> View in 3D
        </RouterLink>
        <RouterLink v-if="!orphanOf(selected)" class="button-link" :to="open3d(selected)">
          <AppIcon name="cube" /> Open site in 3D
        </RouterLink>
        <button
          v-if="canDelete"
          type="button"
          class="danger"
          data-testid="delete-export"
          @click="deleteOne(selected)"
        >
          <AppIcon name="trash" /> Delete
        </button>
        <button type="button" @click="emit('show', null)"><AppIcon name="close" /> Close</button>
      </div>
    </section>

    <div class="bulk">
      <label class="check-all">
        <input
          type="checkbox"
          :checked="allState === 'all'"
          :indeterminate="allState === 'some'"
          :disabled="!exports.length"
          @change="toggleAll"
        />
        {{
          checked.size
            ? `${checked.size} selected · ${formatBytes(checkedBytes)}`
            : `${exports.length} exports`
        }}
      </label>
    </div>
    <div v-if="checked.size" class="bulk-actions">
      <a class="button-link primary" :href="archiveHref([...checked])" download>
        <AppIcon name="zip" /> Download {{ checked.size }} as ZIP
      </a>
      <button v-if="canDelete" type="button" class="danger" @click="confirming = true">
        <AppIcon name="trash" /> Delete {{ checked.size }}
      </button>
    </div>

    <p v-if="exports.length && !checked.size" class="muted hint">
      Tick exports to download them as one ZIP{{ canDelete ? ' or delete them' : '' }}.
    </p>

    <table class="list">
      <tbody>
        <tr v-for="r in sorted" :key="r.id" :class="{ current: r.id === selectedId }">
          <td class="check">
            <input
              type="checkbox"
              :checked="checked.has(r.id)"
              :aria-label="`Select ${r.filename}`"
              @change="toggle(r.id)"
            />
          </td>
          <td class="file" :title="r.filename">
            {{ r.filename }}
            <small>
              <span v-if="orphanOf(r)" class="orphan-tag" :title="orphanOf(r)!">orphan</span>
              {{ r.siteName }} · {{ formatBytes(r.sizeBytes) }}
            </small>
          </td>
          <td class="row-actions">
            <button type="button" title="Show on the map" @click="emit('show', r.id)">
              <AppIcon name="focus" /> Show
            </button>
            <a class="button-link" :href="downloadHref(r)" download title="Download">
              <AppIcon name="download" />
            </a>
            <button
              v-if="canDelete"
              type="button"
              class="ghost danger-text"
              :aria-label="`Delete ${r.filename}`"
              title="Delete"
              @click="deleteOne(r)"
            >
              <AppIcon name="trash" />
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-if="!exports.length" class="muted">No exports yet. Export a site from its 3D view.</p>

    <ConfirmDialog
      v-if="confirming"
      :title="checked.size === 1 ? 'Delete export' : `Delete ${checked.size} exports`"
      confirm-label="Delete"
      :busy="busy"
      :error="error"
      @confirm="deleteChecked"
      @close="closeConfirm"
    >
      <template v-if="checkedList.length === 1">
        Delete <strong>{{ checkedList[0]!.filename }}</strong> from the server? This cannot be
        undone.
      </template>
      <template v-else>
        Delete {{ checked.size }} export files from the server? This cannot be undone.
      </template>
    </ConfirmDialog>
  </div>
</template>

<style scoped>
.exports {
  display: grid;
  gap: var(--space-2);
}
.details {
  display: grid;
  gap: 3px;
  font-size: var(--text-sm);
  border: 1px solid #3ee8d0;
  border-radius: var(--radius);
  padding: var(--space-2) var(--space-3);
}
.details .name {
  word-break: break-all;
}
.ops {
  margin: 0;
  padding-left: 18px;
}
.orphan {
  padding: var(--space-1) var(--space-2);
  border: 1px solid var(--color-warning);
  border-radius: var(--radius);
  background: rgb(227 179 65 / 10%);
}
.orphan-tag {
  margin-right: 4px;
  padding: 0 6px;
  border: 1px solid var(--color-warning);
  border-radius: 999px;
  color: var(--color-warning);
  font-size: var(--text-xs);
}
.note {
  font-style: italic;
}
.actions,
.bulk-actions {
  display: flex;
  gap: var(--space-2);
  flex-wrap: wrap;
  margin-top: 4px;
}
.bulk {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-2);
}
.check-all {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-sm);
}
.list {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--text-sm);
}
.list th {
  text-align: left;
  font-weight: 600;
  opacity: 0.7;
  padding: 4px;
}
.list td {
  padding: 6px 4px;
  border-top: 1px solid var(--color-border);
  vertical-align: middle;
}
.list tbody tr:nth-child(even) td {
  background: var(--color-row-alt);
}
.list tr.current td {
  background: rgb(62 232 208 / 12%);
}
.check {
  width: 1.5rem;
}
.check input,
.check-all input {
  width: 1.1rem;
  height: 1.1rem;
}
.file {
  max-width: 0;
  width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.file small {
  display: block;
  opacity: 0.7;
}
.row-actions {
  white-space: nowrap;
  text-align: right;
}
.row-actions > * + * {
  margin-left: var(--space-1);
}
.muted {
  opacity: 0.7;
}
.hint {
  margin: 0;
  font-size: var(--text-sm);
}
</style>
