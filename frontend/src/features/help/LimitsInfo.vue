<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

import { formatBytes } from '@/features/map/format'
import AppIcon from '@/shared/AppIcon.vue'
import { describeApiError } from '@/shared/apiErrors'
import { apiFetch } from '@/shared/http'

/** What the server allows and what to expect: sizes, time limits, queue, disk, restarts. */
interface Limits {
  maxUploadBytes: number
  siteWarnPoints: number
  siteMaxPoints: number
  jobTimeoutSeconds: number
  jobWorkers: number
  minFreeBytes: number
  diskFreeBytes: number
}

const open = ref(false)
const limits = ref<Limits | null>(null)
const error = ref<string | null>(null)
const root = ref<HTMLElement | null>(null)

async function toggle(): Promise<void> {
  open.value = !open.value
  if (!open.value) return
  try {
    limits.value = await apiFetch<Limits>('/api/limits')
    error.value = null
  } catch (caught) {
    error.value = describeApiError(caught)
  }
}

const millions = (points: number) => `${Math.round(points / 1e6)} M`
/** Area of `points` at a density, in km², for the examples. */
const km2 = (points: number, perM2: number) => (points / perM2 / 1e6).toFixed(1)
const minutes = (seconds: number) => Math.round(seconds / 60)

function onDocument(event: MouseEvent): void {
  if (open.value && root.value && !root.value.contains(event.target as Node)) open.value = false
}
onMounted(() => document.addEventListener('click', onDocument))
onBeforeUnmount(() => document.removeEventListener('click', onDocument))
</script>

<template>
  <div ref="root" class="limits">
    <button
      type="button"
      class="limits-button"
      :aria-expanded="open"
      aria-label="Limits and workloads"
      title="Limits and workloads"
      @click="toggle"
    >
      <AppIcon name="info" /> Limits
    </button>
    <div v-if="open" class="limits-box" role="dialog" aria-label="Limits and workloads">
      <h2>Limits and workloads</h2>
      <p v-if="error" class="error-text" role="alert">{{ error }}</p>
      <p v-else-if="!limits" class="muted" role="status">Loading…</p>
      <dl v-else>
        <dt>Uploads</dt>
        <dd>LAS or LAZ, up to {{ formatBytes(limits.maxUploadBytes) }} per file.</dd>

        <dt>Site size</dt>
        <dd>
          Estimated from the tiles a site covers (shown in its Info tab). Above
          <strong>{{ millions(limits.siteWarnPoints) }} points</strong> a build is slow and you are
          warned; above <strong>{{ millions(limits.siteMaxPoints) }}</strong> Build is refused.
          <span class="muted">
            At 10 points/m² {{ millions(limits.siteWarnPoints) }} is about
            {{ km2(limits.siteWarnPoints, 10) }} km²; at 30 points/m² about
            {{ km2(limits.siteWarnPoints, 30) }} km². Split larger areas into several sites.
          </span>
        </dd>

        <dt>Jobs</dt>
        <dd>
          Builds, exports and export 3D views run {{ limits.jobWorkers }} at a time; the others wait
          in a queue. Each step (cutting the tiles, preparing the 3D view) stops after
          {{ minutes(limits.jobTimeoutSeconds) }} min.
        </dd>

        <dt>Disk</dt>
        <dd>
          {{ formatBytes(limits.diskFreeBytes) }} free on the server. Uploads and jobs stop when
          less than {{ formatBytes(limits.minFreeBytes) }} would be left.
        </dd>

        <dt>Restarts</dt>
        <dd>
          A build running when the server restarts fails as “interrupted” (press Rebuild; the
          previous 3D view stays). An export in progress is lost: export again. Data, sessions and
          edit locks are kept.
        </dd>

        <dt>3D view</dt>
        <dd>
          The point budget (Display tab, - and =) limits what your browser draws, not the data.
        </dd>
      </dl>
    </div>
  </div>
</template>

<style scoped>
.limits {
  position: relative;
}
.limits-button {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
}
.limits-box {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  z-index: 2000;
  width: min(30rem, 92vw);
  max-height: calc(100vh - 80px);
  overflow-y: auto;
  padding: var(--space-3);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-lg);
  background: var(--color-surface);
  box-shadow: 0 12px 40px rgb(0 0 0 / 55%);
}
h2 {
  margin: 0 0 var(--space-2);
  color: var(--color-text-muted);
  font-size: var(--text-sm);
  letter-spacing: 0.06em;
  text-transform: uppercase;
}
dl {
  display: grid;
  grid-template-columns: 6rem 1fr;
  gap: var(--space-2) var(--space-3);
  margin: 0;
  font-size: var(--text-sm);
}
dt {
  font-weight: 600;
}
dd {
  margin: 0;
}
.muted {
  display: block;
  margin-top: 2px;
  color: var(--color-text-muted);
}
</style>
