<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'

import { downloadHref } from '@/features/exports/api'
import ModalDialog from '@/features/map/ModalDialog.vue'
import { formatBytes, formatExactCount } from '@/features/map/format'
import AppIcon from '@/shared/AppIcon.vue'

import type { ExportFormat } from './api'
import type { SiteExport } from './useSiteExport'

const NOTE_MAX = 1000

const props = defineProps<{
  siteName: string
  projectId: string
  siteId: string
  /** Points of the site's current build, shown so the person knows what goes out. */
  pointCount: number | null
  crs: string | null
  entry: SiteExport
}>()

const emit = defineEmits<{ submit: [format: ExportFormat, note: string | null]; close: [] }>()

const format = ref<ExportFormat>('laz')
const note = ref('')
const running = computed(() => ['starting', 'queued', 'running'].includes(props.entry.state))
const done = computed(() => props.entry.state === 'done' && props.entry.result)
const exportsLink = computed(() => ({
  path: '/exports',
  query: { projectId: props.projectId, siteId: props.siteId },
}))

function submit(): void {
  if (running.value) return
  emit('submit', format.value, note.value.trim() || null)
}
</script>

<template>
  <ModalDialog
    :title="`Export ${siteName}`"
    width="28rem"
    :dismissible="!running"
    @close="emit('close')"
  >
    <div v-if="done && entry.result" class="result" role="status" data-testid="export-done">
      <p><strong>Export ready.</strong> {{ entry.result.filename }}</p>
      <p class="muted">
        {{ formatExactCount(entry.result.pointCount) }} points ·
        {{ formatBytes(entry.result.sizeBytes) }} · {{ entry.result.crs ?? 'no CRS' }}
      </p>
      <div class="links">
        <a class="button-link primary" :href="downloadHref(entry.result)" download>
          <AppIcon name="download" />
          Download
        </a>
        <RouterLink class="button-link" :to="exportsLink">See all exports</RouterLink>
      </div>
    </div>

    <form v-else id="export-form" class="export-form" @submit.prevent="submit">
      <p class="muted">
        Writes the current 3D data of this site<template v-if="pointCount !== null">
          ({{ formatExactCount(pointCount) }} points<template v-if="crs">, {{ crs }}</template
          >)</template
        >
        to a new file. Exports are kept on the Exports page.
      </p>
      <fieldset :disabled="running">
        <legend>Format</legend>
        <label class="choice">
          <input v-model="format" type="radio" name="export-format" value="laz" />
          <span><strong>LAZ</strong> <span class="muted">compressed, smaller</span></span>
        </label>
        <label class="choice">
          <input v-model="format" type="radio" name="export-format" value="las" />
          <span
            ><strong>LAS</strong>
            <span class="muted">uncompressed, about 10 times larger</span></span
          >
        </label>
      </fieldset>
      <label for="export-note" class="field-label">Note (optional)</label>
      <textarea
        id="export-note"
        v-model="note"
        rows="3"
        :maxlength="NOTE_MAX"
        :disabled="running"
        placeholder="For example: ground and water only, for the erosion model"
      />
      <div v-if="running" class="progress" role="status" aria-live="polite">
        <progress aria-label="Export progress" max="100" :value="entry.progress ?? undefined" />
        <span class="muted">
          {{ entry.state === 'queued' ? 'Waiting in the queue…' : 'Writing the file…' }}
        </span>
      </div>
      <p v-if="entry.state === 'failed' && entry.error" class="error-text" role="alert">
        {{ entry.error }}
      </p>
    </form>

    <template #footer>
      <template v-if="done">
        <button type="button" @click="emit('close')">Close</button>
      </template>
      <template v-else>
        <button type="button" :disabled="running" @click="emit('close')">Cancel</button>
        <button type="submit" form="export-form" class="primary" :disabled="running">
          {{ running ? 'Exporting…' : `Export as ${format.toUpperCase()}` }}
        </button>
      </template>
    </template>
  </ModalDialog>
</template>

<style scoped>
.export-form,
.result {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

fieldset {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  border: 0;
}

legend,
.field-label {
  margin-bottom: var(--space-1);
  color: var(--color-text-muted);
  font-size: var(--text-sm);
  font-weight: 600;
}

.choice {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  cursor: pointer;
}

textarea {
  width: 100%;
  padding: var(--space-2);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius);
  background: var(--color-bg);
  color: var(--color-text);
  font: inherit;
  resize: vertical;
}

.progress {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}

progress {
  width: 100%;
}

.result p {
  overflow-wrap: anywhere;
}

.links {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
</style>
