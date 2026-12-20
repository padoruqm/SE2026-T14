<script setup lang="ts">
import { ICONS, type IconName } from '@/shared/icons'

export type AnnotationIconName = Extract<IconName, 'pin' | 'download' | 'search' | 'map' | 'list'>

/** The app icon set under the name the annotation code uses. */
defineProps<{ name: AnnotationIconName; size?: number }>()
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
