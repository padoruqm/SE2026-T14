<script setup lang="ts">
/** A round avatar with the first letters of the name, in the role's colour (amber: editing). */
withDefaults(
  defineProps<{
    name: string
    role: 'admin' | 'editor' | 'viewer'
    editing?: boolean
    size?: number
  }>(),
  { editing: false, size: 22 },
)
</script>

<template>
  <span
    class="avatar"
    :class="[role, { editing }]"
    :style="{ width: `${size}px`, height: `${size}px`, fontSize: `${Math.round(size * 0.45)}px` }"
    :title="`${name} (${role})`"
    aria-hidden="true"
    >{{ name.slice(0, 2) }}</span
  >
</template>

<style scoped>
.avatar {
  display: inline-grid;
  flex: none;
  place-items: center;
  border: 2px solid var(--color-surface);
  border-radius: 50%;
  background: #3b82f6;
  color: #fff;
  font-weight: 700;
  line-height: 1;
  text-transform: uppercase;
  box-shadow: 0 0 0 1px rgb(255 255 255 / 15%);
}
.avatar.admin {
  background: #c2410c;
}
.avatar.viewer {
  background: #64748b;
}
.avatar.editing {
  background: var(--color-warning);
  color: #111;
}
</style>
