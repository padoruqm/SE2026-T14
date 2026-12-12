<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router'

import { UserMenu } from '@/features/auth'
import PeopleMenu from '@/features/people/PeopleMenu.vue'
import { startPresence } from '@/features/people/usePresence'
import AppLogo from '@/shared/AppLogo.vue'

startPresence()

// Add the Library link here once that page exists.
const links = [
  { to: '/', label: 'Map' },
  { to: '/upload', label: 'Upload' },
]
</script>

<template>
  <div class="app-shell">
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
