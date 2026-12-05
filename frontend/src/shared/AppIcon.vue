<script setup lang="ts">
export type IconName =
  | 'logo'
  | 'reset'
  | 'panel'
  | 'chevron'
  | 'upload'
  | 'file'
  | 'lock'
  | 'logout'
  | 'plus'
  | 'alert'
  | 'eye'
  | 'eye-off'
  | 'close'

defineProps<{ name: IconName; size?: number }>()

const PATHS: Record<IconName, string> = {
  logo: 'M12 3 3 8l9 5 9-5-9-5ZM3 12.5l9 5 9-5M3 16.5l9 5 9-5',
  reset: 'M4 12a8 8 0 1 0 2.5-5.8M4 4v4.5h4.5',
  panel: 'M3 5h18v14H3zM15 5v14',
  chevron: 'm6 9 6 6 6-6',
  upload: 'M12 16V4m0 0L7 9m5-5 5 5M4 16v4h16v-4',
  file: 'M7 3h7l5 5v13H7zM14 3v5h5',
  lock: 'M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3',
  logout: 'M10 4H5v16h5M15 8l4 4-4 4M19 12H9',
  plus: 'M12 5v14M5 12h14',
  alert: 'M12 4 2.5 20h19L12 4ZM12 10v4.5M12 17.5v.01',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12ZM12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5Z',
  'eye-off':
    'M2 12s4-7 10-7c2 0 3.8.8 5.3 1.9M22 12s-4 7-10 7c-2 0-3.8-.8-5.3-1.9M9.9 9.9a3 3 0 0 0 4.2 4.2M3 3l18 18',
  close: 'M6 6l12 12M18 6 6 18',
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
