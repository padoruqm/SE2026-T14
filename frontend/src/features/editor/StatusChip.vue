<script setup lang="ts">
import type { SiteStatus } from './api'

defineProps<{ status: SiteStatus }>()
</script>

<template>
  <span class="chip" :data-status="status">{{ status }}</span>
</template>

<style scoped>
.chip {
  padding: 0 var(--space-2);
  border: 1px solid currentcolor;
  border-radius: 999px;
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  line-height: 1.4;
}

.chip[data-status='empty'] {
  border-style: dashed;
  color: var(--status-empty);
}

.chip[data-status='building'] {
  color: var(--status-building);
}

.chip[data-status='ready'] {
  background: rgb(47 129 247 / 20%);
  color: var(--status-ready);
}

.chip[data-status='stale'] {
  color: var(--status-stale);
}

.chip[data-status='failed'] {
  background: rgb(240 68 56 / 16%);
  color: var(--status-failed);
}
</style>
