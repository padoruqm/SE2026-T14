<script lang="ts">
/** Row 1 looks at the cloud, row 2 edits the recipe (the steps of the next build). */
export const EDITOR_TABS = [
  { id: 'info', label: 'Info', row: 1 },
  { id: 'camera', label: 'Camera', row: 1 },
  { id: 'display', label: 'Display', row: 1 },
  { id: 'measure', label: 'Measure', row: 1 },
  { id: 'annotate', label: 'Annotate', row: 1 },
  { id: 'cut', label: 'Cut', row: 2 },
  { id: 'filter', label: 'Filter', row: 2 },
  { id: 'polygon', label: 'Polygon', row: 2 },
  { id: 'recipe', label: 'Recipe', row: 2 },
] as const

export type EditorTab = (typeof EDITOR_TABS)[number]['id']
</script>

<script setup lang="ts">
import { computed, useTemplateRef } from 'vue'

import { tabHold } from './tabLock'

const tab = defineModel<EditorTab>('tab', { default: 'info' })
withDefaults(defineProps<{ inUse?: EditorTab[] }>(), { inUse: () => [] })

// While a tool is half done on its tab, the other tabs are shut (see tabLock.ts).
const hold = computed(() => tabHold())
const blocked = (id: EditorTab) => !!hold.value && hold.value.tab !== id

const buttons = useTemplateRef<HTMLButtonElement[]>('buttons')
const rows = [1, 2].map((row) => EDITOR_TABS.filter((item) => item.row === row))

function onKeydown(event: KeyboardEvent): void {
  const count = EDITOR_TABS.length
  const current = EDITOR_TABS.findIndex((item) => item.id === tab.value)
  const target = {
    ArrowRight: (current + 1) % count,
    ArrowLeft: (current + count - 1) % count,
    Home: 0,
    End: count - 1,
  }[event.key]
  if (target === undefined || hold.value) return
  event.preventDefault()
  const id = EDITOR_TABS[target]!.id
  tab.value = id
  buttons.value?.find((button) => button.id === `tab-${id}`)?.focus()
}
</script>

<template>
  <aside class="side-panel">
    <div class="tabs" role="tablist" aria-label="Editor tools" @keydown="onKeydown">
      <div v-for="(items, index) in rows" :key="index" class="tab-row" role="none">
        <button
          v-for="item in items"
          :id="`tab-${item.id}`"
          ref="buttons"
          :key="item.id"
          type="button"
          role="tab"
          class="tab"
          :aria-selected="tab === item.id"
          :aria-controls="`tabpanel-${item.id}`"
          :tabindex="tab === item.id ? 0 : -1"
          :disabled="blocked(item.id)"
          :title="blocked(item.id) ? `${hold!.reason} first` : undefined"
          @click="tab = item.id"
        >
          {{ item.label }}
          <template v-if="inUse.includes(item.id)">
            <span class="dot" aria-hidden="true" />
            <span class="sr-only">(in use)</span>
          </template>
        </button>
      </div>
    </div>
    <div
      v-for="item in EDITOR_TABS"
      :id="`tabpanel-${item.id}`"
      :key="item.id"
      role="tabpanel"
      class="tab-panel"
      :aria-labelledby="`tab-${item.id}`"
      :hidden="tab !== item.id"
    >
      <slot :name="item.id" />
    </div>
  </aside>
</template>

<style scoped>
.side-panel {
  display: flex;
  flex-direction: column;
  width: var(--panel-w);
  min-height: 0;
  border-left: 1px solid var(--color-border);
  background: var(--color-surface);
}

/* Two rows, so every tab shows without scrolling sideways: viewing tools, then recipe tools. */
.tabs {
  display: flex;
  flex: none;
  flex-direction: column;
  border-bottom: 1px solid var(--color-border);
}

.tab-row {
  display: flex;
}

.tab-row + .tab-row {
  border-top: 1px solid var(--color-border);
  background: rgb(0 0 0 / 14%);
}

.tab {
  position: relative;
  flex: 1 1 auto;
  min-width: 0;
  min-height: 2.25rem;
  padding: 0 var(--space-2);
  font-size: var(--text-sm);
  border: 0;
  border-bottom: 2px solid transparent;
  border-radius: 0;
  background: transparent;
  color: var(--color-text-muted);
}

.tab:hover {
  background: var(--color-surface-raised);
  color: var(--color-text);
}

.tab[aria-selected='true'] {
  border-bottom-color: var(--color-accent);
  color: var(--color-text);
}

.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--color-accent);
}

.tab-panel {
  flex: 1 1 auto;
  min-height: 0;
  padding: var(--space-4);
  overflow-y: auto;
}

.tab-panel :deep(h2),
.tab-panel :deep(h3) {
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
}

.tab-panel :deep(section + section) {
  margin-top: var(--space-4);
  padding-top: var(--space-4);
  border-top: 1px solid var(--color-border);
}

@media (max-width: 899px) {
  /* A sheet over the bottom of the canvas, so the canvas keeps its size. */
  .side-panel {
    position: absolute;
    right: 0;
    bottom: 0;
    left: 0;
    z-index: 3;
    width: auto;
    max-height: min(60%, 28rem);
    border-top: 1px solid var(--color-border-strong);
    border-left: 0;
    box-shadow: 0 -8px 24px rgb(0 0 0 / 45%);
  }
}
</style>
