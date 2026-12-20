<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue'

import { formatArea, formatPointCount } from '@/features/map/format'
import { setProjectOrder } from '@/features/projects/api'
import { describeApiError } from '@/shared/apiErrors'

import AppIcon from '@/shared/AppIcon.vue'

import ProjectManage from './ProjectManage.vue'
import type { Workspace } from './useWorkspace'

/**
 * Every project: shown or hidden on the map (all at once too), solo, zoom; a click opens it.
 * Editors also reorder (drag the grip, or Up/Down), rename, recolour and delete.
 */
const props = defineProps<{ workspace: Workspace; canManage: boolean; editingId: string | null }>()
const emit = defineEmits<{ open: [id: string]; zoom: [id: string]; deleted: [id: string] }>()

const managing = ref<string | null>(null)
const orderError = ref<string | null>(null)
async function saveOrder(): Promise<void> {
  orderError.value = null
  try {
    await setProjectOrder(projects.value.map((p) => p.project.id))
  } catch (caught) {
    orderError.value = describeApiError(caught)
    await props.workspace.reload()
  }
}
function move(index: number, delta: number): void {
  props.workspace.move(index, index + delta)
  void saveOrder()
}

// Drag by the grip (pointer events, so it works with touch too).
const list = useTemplateRef<HTMLUListElement>('list')
const dragging = ref<string | null>(null)
function startDrag(event: PointerEvent, id: string): void {
  // Listeners on the window: the dragged row moves in the DOM, which drops pointer capture.
  dragging.value = id
  let moved = false
  const onMove = (e: PointerEvent) => {
    const rows = Array.from(list.value?.children ?? []) as HTMLElement[]
    const from = projects.value.findIndex((p) => p.project.id === id)
    let to = rows.findIndex((row) => {
      const r = row.getBoundingClientRect()
      return e.clientY < r.top + r.height / 2
    })
    if (to === -1) to = rows.length - 1
    else if (to > from) to -= 1
    if (to !== from && to >= 0) {
      props.workspace.move(from, to)
      moved = true
    }
  }
  const onUp = () => {
    window.removeEventListener('pointermove', onMove)
    window.removeEventListener('pointerup', onUp)
    window.removeEventListener('pointercancel', onUp)
    dragging.value = null
    if (moved) void saveOrder()
  }
  window.addEventListener('pointermove', onMove)
  window.addEventListener('pointerup', onUp)
  window.addEventListener('pointercancel', onUp)
  void event
}

const projects = computed(() => props.workspace.projects.value)
const shown = computed(() => projects.value.filter((p) => props.workspace.isVisible(p.project.id)))
const allState = computed(() =>
  shown.value.length === 0 ? 'none' : shown.value.length === projects.value.length ? 'all' : 'some',
)
function onDeleted(id: string): void {
  managing.value = null
  emit('deleted', id)
}

function setAll(visible: boolean): void {
  for (const p of projects.value) props.workspace.setVisible(p.project.id, visible)
}
</script>

<template>
  <div class="projects">
    <p v-if="workspace.loading.value && !workspace.loaded.value" class="muted">Loading…</p>
    <p v-else-if="workspace.error.value" class="error">{{ workspace.error.value }}</p>
    <p v-else-if="!projects.length" class="muted">
      No projects yet. Inspect a LAS/LAZ file or a folder of tiles below to start one.
    </p>
    <div v-if="projects.length" class="all">
      <label>
        <input
          type="checkbox"
          :checked="allState === 'all'"
          :indeterminate="allState === 'some'"
          @change="setAll(allState !== 'all')"
        />
        {{ allState === 'all' ? 'Hide all' : 'Show all' }}
      </label>
      <span class="muted">{{ shown.length }} / {{ projects.length }} on the map</span>
    </div>
    <p v-if="orderError" class="error">{{ orderError }}</p>
    <ul ref="list" class="list striped" :class="{ manage: canManage }" aria-label="Projects">
      <li
        v-for="(entry, index) in projects"
        :key="entry.project.id"
        :class="{ dragging: dragging === entry.project.id }"
        :data-testid="`project-${entry.project.id}`"
      >
        <span
          v-if="canManage"
          class="grip"
          title="Drag to reorder"
          aria-hidden="true"
          @pointerdown.prevent="startDrag($event, entry.project.id)"
        >
          <AppIcon name="grip" />
        </span>
        <input
          type="checkbox"
          :checked="workspace.isVisible(entry.project.id)"
          :aria-label="`Show ${entry.project.name} on the map`"
          @change="
            workspace.setVisible(entry.project.id, ($event.target as HTMLInputElement).checked)
          "
        />
        <button type="button" class="open" @click="emit('open', entry.project.id)">
          <span class="swatch" :style="{ background: entry.color }" />
          <span class="text">
            <strong>{{ entry.project.name }}</strong>
            <small>
              {{ entry.project.tileCount }} tiles · {{ entry.project.siteCount }} sites
              <template v-if="entry.project.stats">
                · {{ formatPointCount(entry.project.stats.pointCount) }} pts ·
                {{ formatArea(entry.project.stats.areaKm2) }}</template
              >
              <span v-if="entry.project.lock" class="editing-by">
                · <AppIcon name="pencil" :size="12" /> {{ entry.project.lock.heldBy }}</span
              >
            </small>
          </span>
        </button>
        <div class="row-actions">
          <button
            type="button"
            title="Show only this project"
            @click="workspace.solo(entry.project.id)"
          >
            <AppIcon name="eye" /> Solo
          </button>
          <button type="button" title="Zoom to it" @click="emit('zoom', entry.project.id)">
            <AppIcon name="fit" /> Zoom
          </button>
          <button
            v-if="canManage"
            type="button"
            title="Rename, colour, order, delete"
            :aria-expanded="managing === entry.project.id"
            :aria-label="`Manage ${entry.project.name}`"
            @click="managing = managing === entry.project.id ? null : entry.project.id"
          >
            <AppIcon name="more" />
          </button>
        </div>
        <ProjectManage
          v-if="managing === entry.project.id"
          class="manage-box"
          :entry="entry"
          :holds-lock="editingId === entry.project.id"
          movable
          :first="index === 0"
          :last="index === projects.length - 1"
          @move="move(index, $event)"
          @changed="workspace.reload()"
          @deleted="onDeleted(entry.project.id)"
        />
      </li>
    </ul>
  </div>
</template>

<style scoped>
.all {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 var(--space-1) var(--space-2);
  font-size: var(--text-sm);
}
.all label {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}
.list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 2px;
}
.list li {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  transition: background-color 0.1s;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-1);
  border-radius: var(--radius);
}
.list.manage li {
  grid-template-columns: auto auto minmax(0, 1fr);
}
/* Under the name, so the name keeps the whole width. */
.row-actions {
  grid-column: -2;
  justify-self: end;
}
.manage-box {
  grid-column: 1 / -1;
}
.grip {
  display: flex;
  padding: var(--space-1) 0;
  color: var(--color-text-muted);
  cursor: grab;
  touch-action: none;
  user-select: none;
}
.editing-by {
  white-space: nowrap;
}
.list li.dragging {
  outline: 1px dashed var(--color-accent);
}
.list li:hover {
  background: var(--color-surface-raised);
}
input[type='checkbox'] {
  width: 1.1rem;
  height: 1.1rem;
}
.open {
  display: flex;
  align-items: flex-start;
  justify-content: flex-start;
  gap: var(--space-2);
  min-width: 0;
  height: auto;
  padding: var(--space-1) 0;
  border: 0;
  background: none;
  text-align: left;
}
.swatch {
  flex: none;
  width: 12px;
  height: 12px;
  margin-top: 4px;
  border-radius: 3px;
}
.text {
  display: grid;
  min-width: 0;
}
.text strong {
  overflow-wrap: anywhere;
}
.text small {
  color: var(--color-text-muted);
  white-space: normal;
}
.row-actions {
  display: flex;
  gap: var(--space-1);
}
.muted {
  color: var(--color-text-muted);
}
.error {
  color: var(--color-danger);
}
</style>
