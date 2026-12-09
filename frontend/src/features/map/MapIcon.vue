<script setup lang="ts">
import AppIcon, { type IconName } from '@/shared/AppIcon.vue'

export type MapIconName = IconName

/** The app icon set under the name the map code uses. */
defineProps<{ name: MapIconName; size?: number }>()
</script>

<template>
  <AppIcon :name="name" :size="size" />
</template>
