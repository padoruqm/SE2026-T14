<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from 'vue'

import AppIcon from '@/shared/AppIcon.vue'
import { COMPACT_VIEWPORT, useMediaQuery } from '@/shared/useMediaQuery'

import {
  allVisible,
  classRows,
  isAllVisible,
  isKeyVisible,
  soloClass,
  toggleClass,
  type ClassCounts,
  type ClassRow,
  type ClassVisibility,
} from './classVisibility'

const props = withDefaults(
  defineProps<{
    /** Which classes the view draws; the rows become toggles when this is given. */
    visibility?: ClassVisibility | null
    /** Points per class in the build; the classes it has are listed first. */
    counts?: ClassCounts | null
  }>(),
  { visibility: null, counts: null },
)
const emit = defineEmits<{ 'update:visibility': [visibility: ClassVisibility] }>()

// Starts closed where the legend would cover too much of the canvas. As a filter it is a tool,
// so it stays open on a laptop screen (1366 x 768) and only closes on small ones.
const open = ref(
  !useMediaQuery(props.visibility ? '(max-width: 899px), (max-height: 649px)' : COMPACT_VIEWPORT)
    .value,
)
const showMore = ref(false)

const groups = computed(() => classRows(props.counts))
const rows = computed(() =>
  showMore.value ? [...groups.value.present, ...groups.value.more] : groups.value.present,
)
const interactive = computed(() => props.visibility !== null)
const hiddenAny = computed(() => !!props.visibility && !isAllVisible(props.visibility))

function visible(row: ClassRow): boolean {
  return !props.visibility || isKeyVisible(props.visibility, row.key)
}

function compact(count: number | null): string {
  if (count === null) return ''
  if (count >= 1e6) return `${(count / 1e6).toFixed(1)}M`
  if (count >= 1e3) return `${Math.round(count / 1e3)}k`
  return String(count)
}

const LONG_PRESS_MS = 500
let pressTimer: ReturnType<typeof setTimeout> | null = null
let longPressed = false

function cancelPress(): void {
  if (pressTimer) clearTimeout(pressTimer)
  pressTimer = null
}

// Holding a row (a finger on a tablet) shows only that class, like Alt + click.
function startPress(row: ClassRow): void {
  cancelPress()
  longPressed = false
  pressTimer = setTimeout(() => {
    longPressed = true
    if (props.visibility) emit('update:visibility', soloClass(props.visibility, row.key))
  }, LONG_PRESS_MS)
}

function onClick(row: ClassRow, event: MouseEvent): void {
  cancelPress()
  if (longPressed) {
    longPressed = false
    return
  }
  if (!props.visibility) return
  emit(
    'update:visibility',
    event.altKey ? soloClass(props.visibility, row.key) : toggleClass(props.visibility, row.key),
  )
}

onBeforeUnmount(cancelPress)
</script>

<template>
  <section class="classification-legend" aria-labelledby="classification-legend-title">
    <div class="head">
      <h2 id="classification-legend-title">
        <button
          type="button"
          class="toggle"
          :aria-expanded="open"
          aria-controls="classification-legend-list"
          @click="open = !open"
        >
          Classification
          <AppIcon name="chevron" :size="14" :class="{ collapsed: !open }" />
        </button>
      </h2>
      <button
        v-if="hiddenAny"
        type="button"
        class="show-all"
        data-testid="legend-show-all"
        @click="emit('update:visibility', allVisible())"
      >
        Show all
      </button>
    </div>
    <div v-show="open" id="classification-legend-list" class="body">
      <ul>
        <li v-for="row in rows" :key="row.key" :class="{ off: !visible(row) }">
          <button
            v-if="interactive"
            type="button"
            class="row"
            :aria-pressed="visible(row)"
            :aria-label="`${row.code ?? ''} ${row.label}${row.count !== null ? `, ${row.count} points` : ''}`"
            title="Click: show or hide. Alt + click or hold: show only this class."
            @click="onClick(row, $event)"
            @pointerdown="startPress(row)"
            @pointerup="cancelPress"
            @pointerleave="cancelPress"
            @pointercancel="cancelPress"
            @contextmenu.prevent
          >
            <span class="swatch" :style="{ backgroundColor: row.color }" aria-hidden="true" />
            <span class="code">{{ row.code }}</span>
            <span class="label">{{ row.label }}</span>
            <span v-if="row.count !== null" class="count">{{ compact(row.count) }}</span>
            <AppIcon v-if="!visible(row)" name="eye-off" :size="12" class="off-icon" />
          </button>
          <template v-else>
            <span class="swatch" :style="{ backgroundColor: row.color }" aria-hidden="true" />
            <span class="code">{{ row.code }}</span>
            {{ row.label }}
          </template>
        </li>
      </ul>
      <button
        v-if="groups.more.length > 0"
        type="button"
        class="more"
        :aria-expanded="showMore"
        @click="showMore = !showMore"
      >
        {{
          showMore
            ? 'Only the classes in this site'
            : `All standard classes (${groups.more.length} more)`
        }}
      </button>
      <p v-if="interactive" class="hint">
        Click hides or shows. Alt + click or hold: only that one.
      </p>
    </div>
  </section>
</template>

<style scoped>
.classification-legend {
  min-width: 11.5rem;
  max-width: 16rem;
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-lg);
  background: var(--color-overlay);
  backdrop-filter: blur(6px);
  font-size: var(--text-sm);
}

.head {
  display: flex;
  align-items: center;
}

h2 {
  flex: 1;
  font-size: var(--text-sm);
}

.toggle {
  width: 100%;
  justify-content: space-between;
  min-height: 2rem;
  padding: 0 var(--space-3);
  border: 0;
  background: transparent;
  font-weight: 600;
}

.show-all {
  min-height: 1.5rem;
  margin-right: var(--space-2);
  padding: 0 var(--space-2);
  border-radius: 999px;
  font-size: var(--text-xs);
}

.collapsed {
  transform: rotate(-90deg);
}

.body {
  padding: 0 var(--space-3) var(--space-3);
}

ul {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin: 0;
  max-height: 50vh;
  padding: 0;
  overflow-y: auto;
  list-style: none;
}

li {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.row {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: flex-start;
  gap: var(--space-2);
  min-width: 0;
  min-height: 1.5rem;
  padding: 0 var(--space-1);
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: inherit;
  font: inherit;
  text-align: left;
  user-select: none;
  -webkit-touch-callout: none;
}

.row:hover {
  background: rgb(255 255 255 / 8%);
}

li.off .swatch {
  opacity: 0.25;
}

li.off .label,
li.off .count {
  color: var(--color-text-muted);
  text-decoration: line-through;
}

.swatch {
  flex: none;
  width: 0.75rem;
  height: 0.75rem;
  border: 1px solid rgb(255 255 255 / 35%);
  border-radius: 2px;
}

.code {
  min-width: 1.25em;
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.count {
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
}

.off-icon {
  flex: none;
  color: var(--color-text-muted);
}

.more {
  width: 100%;
  min-height: 1.5rem;
  margin-top: var(--space-2);
  border: 0;
  background: transparent;
  color: var(--color-accent);
  font-size: var(--text-xs);
}

.hint {
  margin-top: var(--space-1);
  color: var(--color-text-muted);
  font-size: var(--text-xs);
}

@media (pointer: coarse) {
  .row {
    min-height: 2.5rem;
  }
}
</style>
