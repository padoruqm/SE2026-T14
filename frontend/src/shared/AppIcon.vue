<script setup lang="ts">
import { ICONS, type IconName } from '@/shared/icons'

export type { IconName }

/** An icon of the app set (Lucide, see shared/icons.ts). */
defineProps<{ name: IconName; size?: number }>()
</script>

<template>
  <component
    :is="ICONS[name]"
    class="icon"
    :size="size ?? 16"
    :stroke-width="2"
    aria-hidden="true"
  />
</template>

<style scoped>
.icon {
  flex: none;
}
</style>
