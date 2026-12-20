<script setup lang="ts">
withDefaults(defineProps<{ message: string; title?: string; retryable?: boolean }>(), {
  title: undefined,
  retryable: false,
})

defineEmits<{ retry: [] }>()
</script>

<template>
  <section role="alert" class="error-state">
    <h2 v-if="title">{{ title }}</h2>
    <p class="message">{{ message }}</p>
    <div v-if="retryable || $slots.default" class="actions">
      <button v-if="retryable" type="button" class="primary" @click="$emit('retry')">
        Try again
      </button>
      <slot />
    </div>
  </section>
</template>

<style scoped>
.error-state {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  width: min(100%, 30rem);
  margin: var(--space-5) auto;
  padding: var(--space-4) var(--space-5);
  border: 1px solid var(--color-border);
  border-left: 3px solid var(--color-danger);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
}

h2 {
  color: var(--color-danger);
  font-size: var(--text-lg);
}

.message {
  color: var(--color-text);
}

.actions {
  display: flex;
  align-items: center;
  gap: var(--space-4);
  margin-top: var(--space-2);
}
</style>
