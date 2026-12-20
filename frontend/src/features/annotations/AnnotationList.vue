<script setup lang="ts">
import { useAuth } from '@/features/auth/useAuth'
import MapIcon from '@/features/map/MapIcon.vue'

import { isMeasurement, type Annotation } from './api'
import { formatDate, kindLabel, measurementSummary } from './format'

withDefaults(
  defineProps<{
    annotations: readonly Annotation[]
    selectedId?: string | null
    canEdit?: boolean
    /** Site names by id, to show a name instead of the id. */
    siteNames?: Record<string, string>
    /** What clicking a row does, for its accessible name (the 3D editor flies there). */
    selectVerb?: string | null
    /** False where every annotation is of the same site (the 3D editor). */
    showSite?: boolean
  }>(),
  { selectedId: null, canEdit: false, siteNames: () => ({}), selectVerb: null, showSite: true },
)
const emit = defineEmits<{ select: [id: string]; edit: [id: string]; remove: [id: string] }>()
const auth = useAuth()
</script>

<template>
  <ul class="ann-list" aria-label="Annotations">
    <li
      v-for="annotation in annotations"
      :key="annotation.id"
      class="ann-item"
      :class="{ selected: annotation.id === selectedId }"
      :data-annotation="annotation.id"
    >
      <button
        type="button"
        class="row"
        :aria-current="annotation.id === selectedId ? 'true' : undefined"
        :title="selectVerb ? `${selectVerb} ${annotation.title}` : annotation.title"
        :aria-label="selectVerb ? `${selectVerb} ${annotation.title}` : undefined"
        @click="emit('select', annotation.id)"
      >
        <span
          class="pin"
          :class="[`kind-${annotation.kind}`, { measure: isMeasurement(annotation) }]"
          aria-hidden="true"
        />
        <span class="text">
          <span class="title">{{ annotation.title }}</span>
          <span v-if="annotation.kind !== 'point'" class="measure" data-testid="annotation-measure"
            >{{ kindLabel(annotation.kind) }} · {{ measurementSummary(annotation) }}</span
          >
          <span v-if="annotation.note" class="note muted">{{ annotation.note }}</span>
          <span class="meta muted">
            {{ annotation.createdBy }} · {{ formatDate(annotation.createdAt) }}
            <span
              v-if="showSite && annotation.siteId"
              class="site"
              :class="{ named: siteNames[annotation.siteId] }"
              >{{ siteNames[annotation.siteId] ?? annotation.siteId }}</span
            >
            <slot name="extra" :annotation="annotation" />
          </span>
        </span>
      </button>
      <div v-if="canEdit || auth.isEditor.value" class="actions">
        <button
          type="button"
          class="ghost small icon-only"
          :aria-label="`Edit ${annotation.title}`"
          :disabled="!canEdit"
          :title="canEdit ? `Edit ${annotation.title}` : 'Press Edit (project or site) first'"
          @click="emit('edit', annotation.id)"
        >
          <MapIcon name="pencil" :size="14" />
        </button>
        <button
          type="button"
          class="ghost small icon-only"
          :aria-label="`Delete ${annotation.title}`"
          :disabled="!canEdit"
          :title="canEdit ? `Delete ${annotation.title}` : 'Press Edit (project or site) first'"
          @click="emit('remove', annotation.id)"
        >
          <MapIcon name="trash" :size="14" />
        </button>
      </div>
    </li>
  </ul>
</template>

<style scoped>
.ann-list {
  padding: 0;
  list-style: none;
}

.ann-item {
  display: flex;
  align-items: center;
  border-left: 3px solid transparent;
}

.ann-item:hover {
  background: var(--color-surface-raised);
}

.ann-item.selected {
  border-left-color: #ff3d9a;
  background: var(--color-surface-raised);
}

.row {
  display: flex;
  flex: 1;
  align-items: flex-start;
  justify-content: flex-start;
  gap: var(--space-2);
  min-width: 0;
  min-height: 0;
  padding: var(--space-2) var(--space-3) var(--space-2) calc(var(--space-4) - 3px);
  border: 0;
  border-radius: 0;
  background: transparent;
  text-align: left;
  white-space: normal;
}

.row:hover:not(:disabled) {
  background: transparent;
}

.pin {
  flex: none;
  width: 0.625rem;
  height: 0.625rem;
  margin-top: 0.3rem;
  border: 2px solid #fff;
  border-radius: 50% 50% 50% 0;
  background: #ff3d9a;
  transform: rotate(-45deg);
}

.pin.measure {
  border-color: #1a1a1a;
  background: #ffc400;
}

/* A line: a short stroke; an area: a square (yellow: measurements). */
.pin.kind-line {
  height: 0.25rem;
  margin-top: 0.5rem;
  border: 1px solid #fff;
  border-radius: 2px;
  transform: rotate(-30deg);
}

.pin.kind-polygon {
  border-radius: 2px;
  background: rgb(255 61 154 / 45%);
  border-color: #ff3d9a;
  transform: none;
}

.measure {
  color: var(--color-text);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
}

.text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.title {
  overflow: hidden;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.note {
  display: -webkit-box;
  overflow: hidden;
  font-size: var(--text-sm);
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  overflow-wrap: anywhere;
}

.meta {
  font-size: var(--text-xs);
}

.site {
  white-space: nowrap;
  margin-left: var(--space-1);
  padding: 0 var(--space-1);
  border: 1px solid var(--color-accent);
  border-radius: 999px;
  color: var(--color-accent);
  font-family: var(--font-mono);
}

.site.named {
  font-family: inherit;
}

.actions {
  display: flex;
  flex: none;
  padding-right: var(--space-2);
}

.small {
  min-height: 1.75rem;
}

.icon-only {
  min-width: 1.75rem;
  padding: 0;
}
</style>
