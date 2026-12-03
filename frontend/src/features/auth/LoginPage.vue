<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '@/shared/AppIcon.vue'
import AppLogo from '@/shared/AppLogo.vue'
import { ApiError } from '@/shared/http'

import { safeNext } from './guard'
import { useAuth } from './useAuth'

const auth = useAuth()
const route = useRoute()
const router = useRouter()

const username = ref('')
const password = ref('')
const submitting = ref(false)
const error = ref<string | null>(null)
const ended = route?.query.ended === '1'

function messageFor(caught: unknown): string {
  if (caught instanceof ApiError) {
    if (caught.status === 401) return 'Wrong username or password.'
    return caught.message
  }
  return 'Something went wrong. Please try again.'
}

async function submit() {
  if (submitting.value) return
  submitting.value = true
  error.value = null
  try {
    await auth.login(username.value.trim(), password.value)
    await router.replace(safeNext(route.query.next))
  } catch (caught) {
    error.value = messageFor(caught)
    password.value = ''
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <section class="login-page">
    <form class="login-card" novalidate @submit.prevent="submit">
      <div class="login-brand">
        <AppLogo :size="30" />
        <h1>Sign in</h1>
      </div>

      <p v-if="ended && !error" role="status" class="login-ended">
        Your session ended: this account signed in on another device, or the session expired.
      </p>
      <p v-if="error" role="alert" class="login-error">
        <AppIcon name="alert" :size="16" />
        {{ error }}
      </p>

      <label class="field">
        <span>Username</span>
        <input
          v-model="username"
          type="text"
          name="username"
          autocomplete="username"
          autocapitalize="none"
          spellcheck="false"
          required
          autofocus
          :disabled="submitting"
        />
      </label>
      <label class="field">
        <span>Password</span>
        <input
          v-model="password"
          type="password"
          name="password"
          autocomplete="current-password"
          required
          :disabled="submitting"
        />
      </label>

      <button
        type="submit"
        class="primary"
        :disabled="submitting || username.trim() === '' || password === ''"
      >
        {{ submitting ? 'Signing in…' : 'Sign in' }}
      </button>
    </form>
  </section>
</template>

<style scoped>
.login-page {
  display: flex;
  justify-content: center;
  padding: var(--space-6) var(--space-4);
}

.login-card {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  align-self: flex-start;
  width: min(100%, 24rem);
  margin-top: 10vh;
  padding: var(--space-5);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
  box-shadow: 0 8px 30px rgb(0 0 0 / 35%);
}

.login-brand {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  color: var(--color-accent);
}

.login-brand h1 {
  color: var(--color-text);
  font-size: var(--text-xl);
}

.login-ended {
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-warning);
  border-radius: var(--radius);
  color: var(--color-warning);
  font-size: var(--text-sm);
}

.login-error {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-danger-solid);
  border-radius: var(--radius);
  background: rgb(201 55 44 / 14%);
  color: var(--color-danger);
}

.login-error .icon {
  margin-top: 0.15rem;
}

.field {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  color: var(--color-text-muted);
  font-size: var(--text-sm);
  font-weight: 500;
}

.field input {
  min-height: 2.25rem;
  font-size: var(--text-md);
}

.login-card button {
  min-height: 2.25rem;
  margin-top: var(--space-2);
}

@media (max-width: 479px) {
  .login-page {
    padding: var(--space-4) var(--space-3);
  }

  .login-card {
    margin-top: 0;
    padding: var(--space-4);
  }
}
</style>
