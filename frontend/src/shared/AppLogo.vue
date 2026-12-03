<script setup lang="ts">
/** The app mark: nine dots, light blue to navy along the diagonal (public/favicon.svg). */
withDefaults(defineProps<{ size?: number }>(), { size: 20 })

const SHADES = ['#7dd3fc', '#3b9cf6', '#2563eb', '#1d47b8', '#1e2f7a']
const DOTS = [0, 1, 2].flatMap((row) =>
  [0, 1, 2].map((col) => ({ cx: 7 + col * 9, cy: 7 + row * 9, fill: SHADES[row + col] })),
)
</script>

<template>
  <svg
    class="app-logo"
    viewBox="0 0 32 32"
    :width="size"
    :height="size"
    aria-hidden="true"
    focusable="false"
  >
    <circle v-for="dot in DOTS" :key="`${dot.cx}-${dot.cy}`" v-bind="dot" r="3.6" />
  </svg>
</template>

<style scoped>
.app-logo {
  flex: none;
}
</style>
