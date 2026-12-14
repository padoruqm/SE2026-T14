<script setup lang="ts">
import ToolIcon from './ToolIcon.vue'
import type { SaveState } from './useRecipe'

defineProps<{ state: SaveState; error: string | null }>()
const emit = defineEmits<{ dismiss: [] }>()
</script>

<template>
  <p v-if="error" class="save-status error" role="alert">
    <ToolIcon name="alert" :size="14" />
    <span>{{ error }}</span>
    <button type="button" class="ghost" aria-label="Dismiss message" @click="emit('dismiss')">
      <ToolIcon name="close" :size="12" />
    </button>
  </p>
  <p v-else-if="state === 'saving'" class="save-status muted" role="status">Saving…</p>
  <p v-else-if="state === 'saved'" class="save-status muted" role="status">
    Saved. Rebuild the site to see the result.
  </p>
</template>

<style scoped>
.save-status {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  font-size: var(--text-sm);
}

.error {
  padding: var(--space-2);
  border: 1px solid var(--color-danger-solid);
  border-radius: var(--radius);
  color: var(--color-danger);
}

.error span {
  flex: 1;
}

.error button {
  min-height: 1.25rem;
  padding: 0 var(--space-1);
}
</style>
