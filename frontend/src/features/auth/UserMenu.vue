<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from '@/shared/AppIcon.vue'

import { useAuth } from './useAuth'

const auth = useAuth()
const router = useRouter()
const busy = ref(false)

async function signOut() {
  busy.value = true
  try {
    await auth.logout()
    await router.replace({ name: 'login' })
  } catch {
    // The session is still valid; the button stays so the person can try again.
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div v-if="auth.user.value" class="user-menu">
    <span class="user-name">{{ auth.user.value.username }}</span>
    <span class="role-badge" :class="auth.user.value.role">{{ auth.user.value.role }}</span>
    <button type="button" class="ghost" aria-label="Log out" :disabled="busy" @click="signOut">
      <AppIcon name="logout" />
      <span class="logout-label">Log out</span>
    </button>
  </div>
</template>

<style scoped>
.user-menu {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.user-name {
  max-width: 10rem;
  overflow: hidden;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.role-badge {
  padding: 0 var(--space-2);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.04em;
  line-height: 1.5;
  text-transform: uppercase;
}

.role-badge.editor {
  border-color: var(--color-accent);
  color: var(--color-accent);
}

@media (max-width: 479px) {
  .logout-label {
    display: none;
  }
}
</style>
