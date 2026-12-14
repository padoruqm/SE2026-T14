<script setup lang="ts">
export type ToolIconName =
  | 'filter'
  | 'box'
  | 'polygon'
  | 'scalar'
  | 'trash'
  | 'up'
  | 'down'
  | 'undo'
  | 'close'
  | 'check'
  | 'list'
  | 'alert'

defineProps<{ name: ToolIconName; size?: number }>()

const PATHS: Record<ToolIconName, string> = {
  filter: 'M3 5h18l-7 8v6l-4 2v-8L3 5Z',
  box: 'm12 3 8 4.5v9L12 21l-8-4.5v-9L12 3ZM12 12l8-4.5M12 12v9M12 12 4 7.5',
  polygon: 'M5 8l7-4 7 5-2 10-9 1-3-12Z',
  scalar: 'M4 20V9m5 11V4m5 16v-8m5 8V7',
  trash: 'M4 7h16M10 7V4h4v3M6 7l1 13h10l1-13M10 11v6M14 11v6',
  up: 'm6 15 6-6 6 6',
  down: 'm6 9 6 6 6-6',
  undo: 'M9 14 4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3',
  close: 'M6 6l12 12M18 6 6 18',
  check: 'm5 12.5 4.5 4.5L19 7.5',
  list: 'M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01',
  alert: 'M12 4 2.5 20h19L12 4ZM12 10v4.5M12 17.5v.01',
}
</script>

<template>
  <svg
    class="tool-icon"
    :width="size ?? 16"
    :height="size ?? 16"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.8"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <path :d="PATHS[name]" />
  </svg>
</template>

<style scoped>
.tool-icon {
  flex: none;
}
</style>
