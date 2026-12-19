<script setup lang="ts">
import UserAvatar from '@/features/people/UserAvatar.vue'
import { editingProject } from '@/features/projects/editing'
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import ConfirmDialog from '@/features/map/ConfirmDialog.vue'
import AppIcon from '@/shared/AppIcon.vue'
import { describeApiError } from '@/shared/apiErrors'

import { changePassword } from './api'
import { useAuth } from './useAuth'

const auth = useAuth()
const router = useRouter()
const busy = ref(false)

// Changing one's own password (not while an admin acts as someone).
const changing = ref(false)
const fields = ref({ current: '', next: '', again: '' })
const changeError = ref<string | null>(null)
const changed = ref(false)
async function submitPassword(): Promise<void> {
  const { current, next, again } = fields.value
  changeError.value = null
  if (!next || next !== again) {
    changeError.value = 'The new password and its repeat differ.'
    return
  }
  busy.value = true
  try {
    await changePassword(current, next)
    changing.value = false
    changed.value = true
    fields.value = { current: '', next: '', again: '' }
    setTimeout(() => (changed.value = false), 4000)
  } catch (caught) {
    changeError.value = describeApiError(caught)
  } finally {
    busy.value = false
  }
}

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
    <span class="me" :title="`Signed in as ${auth.user.value.username} (${auth.user.value.role})`">
      <UserAvatar
        :name="auth.user.value.username"
        :role="auth.user.value.role"
        :editing="!!editingProject"
        :size="28"
      />
      <span class="sr-only">{{ auth.user.value.username }}</span>
    </span>
    <span class="role-badge" :class="auth.user.value.role">{{ auth.user.value.role }}</span>
    <button
      v-if="!auth.impersonator.value"
      type="button"
      class="ghost"
      title="Change your password"
      aria-label="Change your password"
      @click="changing = true"
    >
      <AppIcon name="lock" />
    </button>
    <span v-if="changed" class="changed" role="status">Password changed</span>
    <button type="button" class="ghost" aria-label="Log out" :disabled="busy" @click="signOut">
      <AppIcon name="logout" />
      <span class="logout-label">Log out</span>
    </button>
    <ConfirmDialog
      v-if="changing"
      title="Change your password"
      confirm-label="Change password"
      :busy="busy"
      :error="changeError"
      @confirm="submitPassword"
      @close="changing = false"
    >
      <div class="password-fields">
        <label
          >Current password<input
            v-model="fields.current"
            type="password"
            autocomplete="current-password"
        /></label>
        <label
          >New password<input v-model="fields.next" type="password" autocomplete="new-password"
        /></label>
        <label
          >Repeat it<input v-model="fields.again" type="password" autocomplete="new-password"
        /></label>
      </div>
    </ConfirmDialog>
  </div>
</template>

<style scoped>
.password-fields {
  display: grid;
  gap: var(--space-2);
}
.password-fields label {
  display: grid;
  gap: 2px;
  font-size: var(--text-sm);
}
.changed {
  color: var(--color-success, #4ade80);
  font-size: var(--text-sm);
}

.me {
  display: inline-flex;
}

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
