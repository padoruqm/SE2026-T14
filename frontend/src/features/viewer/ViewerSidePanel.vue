<script lang="ts">
export const SIDE_PANEL_TABS = [
  { id: 'info', label: 'Info' },
  { id: 'measure', label: 'Measure' },
  { id: 'crop', label: 'Crop' },
  { id: 'download', label: 'Download' },
] as const

export type SidePanelTab = (typeof SIDE_PANEL_TABS)[number]['id']
</script>

<script setup lang="ts">
import { useTemplateRef } from 'vue'

const tab = defineModel<SidePanelTab>('tab', { default: 'info' })
withDefaults(defineProps<{ inUse?: SidePanelTab[] }>(), { inUse: () => [] })

const buttons = useTemplateRef<HTMLButtonElement[]>('buttons')

function onKeydown(event: KeyboardEvent): void {
  const count = SIDE_PANEL_TABS.length
  const current = SIDE_PANEL_TABS.findIndex((item) => item.id === tab.value)
  const target = {
    ArrowRight: (current + 1) % count,
    ArrowLeft: (current + count - 1) % count,
    Home: 0,
    End: count - 1,
  }[event.key]
  if (target === undefined) return
  event.preventDefault()
  tab.value = SIDE_PANEL_TABS[target]!.id
  buttons.value?.[target]?.focus()
}
</script>

<template>
  <aside class="side-panel">
    <div class="tabs" role="tablist" aria-label="Point cloud tools" @keydown="onKeydown">
      <button
        v-for="item in SIDE_PANEL_TABS"
        :id="`tab-${item.id}`"
        ref="buttons"
        :key="item.id"
        type="button"
        role="tab"
        class="tab"
        :aria-selected="tab === item.id"
        :aria-controls="`tabpanel-${item.id}`"
        :tabindex="tab === item.id ? 0 : -1"
        @click="tab = item.id"
      >
        {{ item.label }}
        <template v-if="inUse.includes(item.id)">
          <span class="dot" aria-hidden="true" />
          <span class="sr-only">(in use)</span>
        </template>
      </button>
    </div>
    <div
      v-for="item in SIDE_PANEL_TABS"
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

.tabs {
  display: flex;
  flex: none;
  border-bottom: 1px solid var(--color-border);
}

.tab {
  position: relative;
  flex: 1;
  min-height: 2.5rem;
  padding: 0 var(--space-2);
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

.tab:focus-visible {
  box-shadow: inset 0 0 0 2px var(--color-accent);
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
