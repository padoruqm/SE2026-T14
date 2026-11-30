<script setup lang="ts">
export type IconName = 'logo' | 'reset' | 'panel' | 'chevron' | 'upload' | 'file'

defineProps<{ name: IconName; size?: number }>()

const PATHS: Record<IconName, string> = {
  logo: 'M12 3 3 8l9 5 9-5-9-5ZM3 12.5l9 5 9-5M3 16.5l9 5 9-5',
  reset: 'M4 12a8 8 0 1 0 2.5-5.8M4 4v4.5h4.5',
  panel: 'M3 5h18v14H3zM15 5v14',
  chevron: 'm6 9 6 6 6-6',
  upload: 'M12 16V4m0 0L7 9m5-5 5 5M4 16v4h16v-4',
  file: 'M7 3h7l5 5v13H7zM14 3v5h5',
}
</script>

<template>
  <svg
    class="icon"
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
.icon {
  flex: none;
}
</style>
