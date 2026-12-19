<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router'

import { UserMenu } from '@/features/auth'
import LimitsInfo from '@/features/help/LimitsInfo.vue'
import PeopleMenu from '@/features/people/PeopleMenu.vue'
import { startPresence } from '@/features/people/usePresence'
import { useActing } from '@/features/admin/useActing'
import { useAuth } from '@/features/auth/useAuth'
import AppIcon from '@/shared/AppIcon.vue'
import AppLogo from '@/shared/AppLogo.vue'

startPresence()
const auth = useAuth()
const acting = useActing()

// Add the Library link here once that page exists.
const links = [{ to: '/', label: 'Map' }]
</script>

<template>
  <div class="app-shell" :class="{ acting: auth.impersonator.value }">
    <div v-if="auth.impersonator.value" class="acting-bar" role="alert">
      <AppIcon name="eye" />
      <span>
        <strong>{{ auth.impersonator.value.username }}</strong> is acting as
        <strong>{{ auth.user.value?.username }}</strong> ({{ auth.user.value?.role }}). Every change
        is logged as {{ auth.impersonator.value.username }} acting as
        {{ auth.user.value?.username }}.
      </span>
      <button type="button" @click="acting.stop()"><AppIcon name="close" /> Stop acting</button>
    </div>
    <header class="app-bar">
      <RouterLink to="/" class="app-title">
        <AppLogo :size="22" />
        Point Cloud Explorer
      </RouterLink>
      <nav class="app-nav" aria-label="Main">
        <RouterLink v-for="link in links" :key="link.to" :to="link.to" class="app-link">
          {{ link.label }}
        </RouterLink>
      </nav>
      <div class="app-bar-end">
        <RouterLink v-if="auth.isAdmin.value" to="/admin" class="button-link admin-link">
          <AppIcon name="lock" /> Admin
        </RouterLink>
        <LimitsInfo v-if="auth.user.value" />
        <PeopleMenu />
        <UserMenu />
      </div>
    </header>
    <main class="app-main">
      <RouterView />
    </main>
  </div>
</template>

<style scoped>
.app-shell {
  display: grid;
  grid-template-rows: var(--topbar-h) minmax(0, 1fr);
  height: 100%;
}

.app-shell.acting {
  grid-template-rows: auto var(--topbar-h) minmax(0, 1fr);
}

.acting-bar {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-1) var(--space-4);
  background: #b91c1c;
  color: #fff;
  font-size: var(--text-sm);
}

.acting-bar span {
  flex: 1;
}

.acting-bar button {
  border-color: #fff;
  background: transparent;
  color: #fff;
}

.app-bar {
  display: flex;
  align-items: center;
  gap: var(--space-5);
  padding: 0 var(--space-4);
  border-bottom: 1px solid var(--color-border);
  background: var(--color-surface);
}

.app-title {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--color-text);
  font-weight: 600;
  letter-spacing: 0.01em;
}

.app-title:hover {
  color: var(--color-text);
  text-decoration: none;
}

.app-title .icon {
  color: var(--color-accent);
}

.app-nav {
  display: flex;
  gap: var(--space-1);
}

.app-link {
  padding: var(--space-1) var(--space-3);
  border-radius: var(--radius);
  color: var(--color-text-muted);
  font-weight: 500;
}

.app-link:hover {
  background: var(--color-surface-hover);
  color: var(--color-text);
  text-decoration: none;
}

.app-link.router-link-exact-active,
.app-link.router-link-active:not([href='/']) {
  background: var(--color-surface-raised);
  color: var(--color-text);
}

.app-bar-end {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-left: auto;
}

.app-main {
  min-height: 0;
  overflow: auto;
}

@media (max-width: 479px) {
  .app-bar {
    gap: var(--space-3);
    padding: 0 var(--space-3);
  }
}
</style>
