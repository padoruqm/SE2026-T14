<script setup lang="ts">
defineProps<{ title: string; message?: string }>()
</script>

<template>
  <section role="status" class="empty-state">
    <h2>{{ title }}</h2>
    <p v-if="message" class="muted">{{ message }}</p>
    <slot />
  </section>
</template>

<style scoped>
.empty-state {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  width: min(100%, 30rem);
  margin: var(--space-5) auto;
  padding: var(--space-4) var(--space-5);
  border: 1px solid var(--color-border);
  border-left: 3px solid var(--color-warning);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
}

h2 {
  font-size: var(--text-lg);
}
</style>
