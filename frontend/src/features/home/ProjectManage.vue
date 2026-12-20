<script setup lang="ts">
import { ref, watch } from 'vue'

import ConfirmDialog from '@/features/map/ConfirmDialog.vue'
import { deleteProject, setProjectColor, updateProject, withLock } from '@/features/projects/api'
import AppIcon from '@/shared/AppIcon.vue'
import { describeApiError } from '@/shared/apiErrors'

import { PROJECT_COLORS, type WorkspaceProject } from './useWorkspace'

/**
 * Rename, colour, order and delete one project (editors). Renaming and deleting need the
 * project lock: held already when the project is being edited, else taken for the change.
 */
const props = defineProps<{
  entry: WorkspaceProject
  /** The project is being edited here: its lock is held. */
  holdsLock: boolean
  /** Show Move up / Move down (the projects list). */
  movable?: boolean
  first?: boolean
  last?: boolean
}>()
const emit = defineEmits<{ changed: []; deleted: []; move: [delta: number] }>()

const SWATCHES = [...PROJECT_COLORS, '#ffffff', '#ff4fd8', '#9ca3af', '#f97316']

const name = ref(props.entry.project.name)
watch(
  () => props.entry.project.name,
  (value) => (name.value = value),
)
const busy = ref(false)
const error = ref<string | null>(null)

async function run(action: () => Promise<unknown>): Promise<boolean> {
  busy.value = true
  error.value = null
  try {
    await action()
    return true
  } catch (caught) {
    error.value = describeApiError(caught)
    return false
  } finally {
    busy.value = false
  }
}

async function rename(): Promise<void> {
  const next = name.value.trim()
  if (!next || next === props.entry.project.name) return
  const id = props.entry.project.id
  if (await run(() => withLock(id, props.holdsLock, () => updateProject(id, { name: next }))))
    emit('changed')
}
async function color(value: string | null): Promise<void> {
  if (await run(() => setProjectColor(props.entry.project.id, value))) emit('changed')
}

const confirming = ref(false)
const deleteError = ref<string | null>(null)
async function remove(): Promise<void> {
  const id = props.entry.project.id
  busy.value = true
  deleteError.value = null
  try {
    await withLock(id, props.holdsLock, () => deleteProject(id))
    confirming.value = false
    emit('deleted')
  } catch (caught) {
    deleteError.value = describeApiError(caught)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="manage">
    <form class="rename" @submit.prevent="rename">
      <input
        v-model="name"
        type="text"
        maxlength="120"
        aria-label="Project name"
        :disabled="busy"
      />
      <button type="submit" :disabled="busy || !name.trim() || name.trim() === entry.project.name">
        <AppIcon name="pencil" /> Rename
      </button>
    </form>

    <div class="colors" role="group" aria-label="Colour on the map">
      <button
        v-for="swatch in SWATCHES"
        :key="swatch"
        type="button"
        class="swatch"
        :class="{ current: entry.color.toLowerCase() === swatch.toLowerCase() }"
        :style="{ background: swatch }"
        :aria-label="`Colour ${swatch}`"
        :disabled="busy"
        @click="color(swatch)"
      />
      <button
        v-if="entry.project.color"
        type="button"
        class="reset"
        :disabled="busy"
        @click="color(null)"
      >
        Default
      </button>
    </div>

    <div class="row">
      <template v-if="movable">
        <button type="button" :disabled="busy || first" @click="emit('move', -1)">
          <AppIcon name="up" /> Up
        </button>
        <button type="button" :disabled="busy || last" @click="emit('move', 1)">
          <AppIcon name="down" /> Down
        </button>
      </template>
      <span class="spacer" />
      <button type="button" class="danger" :disabled="busy" @click="confirming = true">
        <AppIcon name="trash" /> Delete project
      </button>
    </div>
    <p v-if="error" class="error" role="alert">{{ error }}</p>

    <ConfirmDialog
      v-if="confirming"
      title="Delete project"
      confirm-label="Delete project"
      :busy="busy"
      :error="deleteError"
      @confirm="remove"
      @close="confirming = false"
    >
      Delete “{{ entry.project.name }}”? Its {{ entry.project.tileCount }} tiles,
      {{ entry.project.siteCount }} sites and annotations are removed from the server. Exports
      already made stay downloadable. This cannot be undone.
    </ConfirmDialog>
  </div>
</template>

<style scoped>
.manage {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-2);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius);
  background: var(--color-surface);
}
.rename {
  display: flex;
  gap: var(--space-2);
}
.rename input {
  flex: 1;
  min-width: 0;
}
.colors {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.swatch {
  width: 1.5rem;
  min-width: 0;
  height: 1.5rem;
  min-height: 0;
  padding: 0;
  border: 2px solid transparent;
  border-radius: 4px;
}
.swatch.current {
  border-color: var(--color-text);
  box-shadow: 0 0 0 1px var(--color-bg);
}
.reset {
  min-height: 1.5rem;
  padding: 0 var(--space-2);
  font-size: var(--text-xs);
}
.row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.spacer {
  flex: 1;
}
.error {
  margin: 0;
  color: var(--color-danger);
  font-size: var(--text-sm);
}
</style>
