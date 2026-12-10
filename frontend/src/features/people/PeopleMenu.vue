<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, useTemplateRef } from 'vue'
import { RouterLink } from 'vue-router'

import { useAuth } from '@/features/auth/useAuth'

import UserAvatar from './UserAvatar.vue'
import { doing, usePeople, type Person } from './usePresence'

/** The header's people button: who is online and doing what, and when the others were seen. */
const auth = useAuth()
const { people } = usePeople()
const open = ref(false)
const root = useTemplateRef<HTMLElement>('root')

const online = computed(() => people.value.filter((p) => p.online))
const sorted = computed(() =>
  [...people.value].sort(
    (a, b) =>
      Number(b.online) - Number(a.online) ||
      Number(!!b.editing) - Number(!!a.editing) ||
      (b.lastSeenAt ?? '').localeCompare(a.lastSeenAt ?? ''),
  ),
)
const isMe = (p: Person) => p.username === auth.user.value?.username
function linkOf(p: Person) {
  const place = p.place
  if (place?.view === '3d' && place.projectId && place.siteId)
    return `/projects/${encodeURIComponent(place.projectId)}/sites/${encodeURIComponent(place.siteId)}`
  const project = p.editing?.projectId ?? place?.projectId
  return project ? { path: '/', query: { project } } : null
}

function onDocument(event: MouseEvent): void {
  if (open.value && root.value && !root.value.contains(event.target as Node)) open.value = false
}
onMounted(() => document.addEventListener('click', onDocument))
onBeforeUnmount(() => document.removeEventListener('click', onDocument))
</script>

<template>
  <div v-if="auth.user.value" ref="root" class="people">
    <button
      type="button"
      class="people-button"
      :aria-expanded="open"
      aria-haspopup="true"
      :title="`${online.length} online`"
      @click="open = !open"
    >
      <span class="faces" aria-hidden="true">
        <UserAvatar
          v-for="p in online.slice(0, 4)"
          :key="p.username"
          class="face"
          :name="p.username"
          :role="p.role"
          :editing="!!p.editing"
        />
      </span>
      {{ online.length }} online
    </button>
    <div v-if="open" class="people-list" role="dialog" aria-label="People">
      <h2>People</h2>
      <ul>
        <li v-for="p in sorted" :key="p.username" :class="{ offline: !p.online }">
          <span class="avatar-wrap">
            <UserAvatar :name="p.username" :role="p.role" :editing="!!p.editing" :size="26" />
            <span class="dot" :class="{ on: p.online, editing: p.editing }" aria-hidden="true" />
          </span>
          <span class="who">
            <strong>{{ p.username }}<template v-if="isMe(p)"> (you)</template></strong>
            <span class="role" :class="p.role">{{ p.role }}</span>
          </span>
          <span class="what">
            <RouterLink v-if="p.online && linkOf(p)" :to="linkOf(p)!" @click="open = false">{{
              doing(p)
            }}</RouterLink>
            <template v-else>{{ doing(p) }}</template>
          </span>
        </li>
      </ul>
      <p class="muted">
        Editing means holding a project's lock: others can look but not change it until they press
        Done editing (or leave for ten minutes).
      </p>
    </div>
  </div>
</template>

<style scoped>
.people {
  position: relative;
}
.people-button {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
}
.faces {
  display: inline-flex;
}
.face {
  margin-left: -6px;
}
.face:first-child {
  margin-left: 0;
}
.avatar-wrap {
  position: relative;
  display: inline-flex;
}
.avatar-wrap .dot {
  position: absolute;
  right: -2px;
  bottom: -2px;
  border: 2px solid var(--color-surface);
}
.people-list {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  z-index: 2000;
  width: min(26rem, 90vw);
  padding: var(--space-3);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
  box-shadow: 0 12px 40px rgb(0 0 0 / 55%);
}
.people-list h2 {
  margin: 0 0 var(--space-2);
  font-size: var(--text-sm);
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--color-text-muted);
}
ul {
  list-style: none;
  margin: 0;
  padding: 0;
}
li {
  display: grid;
  grid-template-columns: auto auto 1fr;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2);
  border-radius: var(--radius-sm);
}
li:nth-child(even) {
  background: var(--color-row-alt);
}
li.offline {
  opacity: 0.65;
}
.dot {
  width: 11px;
  height: 11px;
  border-radius: 50%;
  background: #6b7280;
}
.dot.on {
  background: #22c55e;
  box-shadow: 0 0 6px #22c55e;
}
.dot.editing {
  background: var(--color-warning);
  box-shadow: 0 0 6px var(--color-warning);
}
.who {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  white-space: nowrap;
}
.role {
  padding: 0 5px;
  border: 1px solid currentColor;
  border-radius: 999px;
  font-size: 10px;
  text-transform: uppercase;
}
.role.editor {
  color: #60a5fa;
}
.role.admin {
  color: #fb923c;
}
.role.viewer {
  color: #94a3b8;
}
.what {
  min-width: 0;
  font-size: var(--text-sm);
  overflow-wrap: anywhere;
}
.muted {
  margin: var(--space-2) 0 0;
  color: var(--color-text-muted);
  font-size: var(--text-xs);
}
</style>
