<script setup lang="ts">
import AppIcon from '@/shared/AppIcon.vue'

import type { LockState } from './useProjectLock'

defineProps<{ state: LockState; heldBy: string | null }>()

defineEmits<{ retry: [] }>()
</script>

<template>
  <div v-if="state === 'lost'" role="alert" class="lock-banner lost">
    <AppIcon name="alert" :size="16" />
    <p v-if="heldBy">
      <strong>{{ heldBy }}</strong> is editing this project. You can look, but changes are off.
    </p>
    <p v-else>You no longer hold the editing lock on this project. Changes are off.</p>
    <button type="button" @click="$emit('retry')">Take the lock again</button>
  </div>
  <div v-else-if="state === 'readonly'" role="status" class="lock-banner readonly">
    <AppIcon name="eye" :size="16" />
    <p>Read-only view. Only editors can change this project.</p>
  </div>
</template>

<style scoped>
.lock-banner {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2) var(--space-4);
  border-bottom: 1px solid var(--color-border);
  font-size: var(--text-sm);
}

.lock-banner p {
  flex: 1;
}

.lost {
  border-bottom-color: var(--color-warning);
  background: rgb(227 179 65 / 12%);
  color: var(--color-warning);
}

.lost strong {
  color: var(--color-text);
}

.readonly {
  background: var(--color-surface);
  color: var(--color-text-muted);
}
</style>
