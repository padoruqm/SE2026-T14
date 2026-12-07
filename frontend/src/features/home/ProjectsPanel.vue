<script setup lang="ts">
import { computed } from 'vue'

import AppIcon from '@/shared/AppIcon.vue'

import type { Workspace } from './useWorkspace'

/**
 * Every project: shown or hidden on the map (all at once too), solo, zoom; a click opens it.
 */
const props = defineProps<{ workspace: Workspace }>()
const emit = defineEmits<{ open: [id: string]; zoom: [id: string] }>()

const projects = computed(() => props.workspace.projects.value)
const shown = computed(() => projects.value.filter((p) => props.workspace.isVisible(p.project.id)))
const allState = computed(() =>
  shown.value.length === 0 ? 'none' : shown.value.length === projects.value.length ? 'all' : 'some',
)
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
    <ul class="list striped" aria-label="Projects">
      <li
        v-for="entry in projects"
        :key="entry.project.id"
        :data-testid="`project-${entry.project.id}`"
      >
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
              {{ entry.project.tileCount }} tiles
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
        </div>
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
/* Under the name, so the name keeps the whole width. */
.row-actions {
  grid-column: -2;
  justify-self: end;
}
.editing-by {
  white-space: nowrap;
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
