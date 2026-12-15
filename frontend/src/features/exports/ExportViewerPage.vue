<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { RouterLink } from 'vue-router'

import { waitForJob } from '@/api/jobs'
import { describeOp, formatClassList, parseRecipe } from '@/features/editor-tools/recipe'
import { formatBytes, formatPointCount } from '@/features/map/format'
import { checkWebGL } from '@/features/viewer/checkWebGL'
import ClassificationLegend from '@/features/viewer/ClassificationLegend.vue'
import { fetchClassCounts, type ClassCounts } from '@/features/viewer/classVisibility'
import {
  COLOR_MODE_OPTIONS,
  disabledColorModes,
  selectDefaultColorMode,
  type ColorMode,
  type PointAttributeInfo,
} from '@/features/viewer/colorModes'
import {
  COLOR_RAMPS,
  DEFAULT_COLOR_RAMP,
  rampCss,
  type ColorRamp,
} from '@/features/viewer/colorRamps'
import { backgroundOption, sceneTheme, useSceneBackground } from '@/features/viewer/sceneBackground'
import ViewerCanvas from '@/features/viewer/ViewerCanvas.vue'
import AppIcon from '@/shared/AppIcon.vue'
import { describeApiError } from '@/shared/apiErrors'
import ErrorState from '@/shared/ErrorState.vue'

import { downloadHref, getExport, orphanReason, prepareExportView, type ExportRecord } from './api'

/**
 * An export's own file in 3D, read-only: no tools, no lock. Works for orphans too, whose site
 * (and maybe project) is gone; the view is prepared from the file the first time.
 */
const props = defineProps<{ id: string }>()

const record = shallowRef<ExportRecord | null>(null)
const error = ref<string | null>(null)
const preparing = ref<number | null>(null)
const webgl = checkWebGL()
let abort: AbortController | null = null

async function load(): Promise<void> {
  abort?.abort()
  const controller = new AbortController()
  abort = controller
  record.value = null
  error.value = null
  preparing.value = null
  try {
    let current = await getExport(props.id, controller.signal)
    record.value = current
    if (!current.viewerUrl) {
      preparing.value = 0
      const done = await waitForJob(await prepareExportView(props.id), {
        signal: controller.signal,
        maxDurationMs: 30 * 60 * 1000,
        onUpdate: (job) => (preparing.value = job.progress ?? 0),
      })
      if (done.state !== 'succeeded') {
        throw new Error(done.error?.message ?? 'The 3D view could not be prepared.')
      }
      current = await getExport(props.id, controller.signal)
      record.value = current
    }
    preparing.value = null
  } catch (caught) {
    if (controller.signal.aborted) return
    preparing.value = null
    error.value =
      caught instanceof Error && !('status' in caught) ? caught.message : describeApiError(caught)
  }
}
watch(() => props.id, load, { immediate: true })
onBeforeUnmount(() => abort?.abort())

const orphan = computed(() => (record.value ? orphanReason(record.value) : null))
const ops = computed(() =>
  record.value ? parseRecipe(record.value.recipe).ops.map(describeOp) : [],
)
const formatDate = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })

// Display only: nothing here is saved anywhere but this browser.
const attributes = ref<PointAttributeInfo[] | null>(null)
const chosenMode = ref<ColorMode | null>(null)
const colorMode = computed<ColorMode>(
  () =>
    chosenMode.value ?? (attributes.value ? selectDefaultColorMode(attributes.value) : 'elevation'),
)
const unavailable = computed(() => (attributes.value ? disabledColorModes(attributes.value) : []))
const pointSize = ref(2)
const ramp = ref<ColorRamp>(DEFAULT_COLOR_RAMP)
const viewerSettings = computed(() => ({ colorRamp: ramp.value }))
const classCounts = ref<ClassCounts | null>(null)
const scene = useSceneBackground()
const theme = computed(() => sceneTheme(scene.background.value))
watch(
  () => record.value?.viewerUrl,
  (url) => {
    classCounts.value = null
    if (url) void fetchClassCounts(url).then((counts) => (classCounts.value = counts))
  },
)
</script>

<template>
  <section class="export-viewer">
    <div class="stage" :class="theme.class" :style="theme.style" @contextmenu.prevent>
      <ErrorState
        v-if="!webgl"
        title="3D view is not available"
        message="Your browser could not start WebGL, which the viewer needs. Turn on hardware acceleration or try another browser."
      />
      <ErrorState
        v-else-if="error"
        title="Cannot show this export"
        :message="error"
        retryable
        @retry="load"
      >
        <RouterLink class="button-link" to="/?view=exports">
          <AppIcon name="map" /> Back to the exports
        </RouterLink>
      </ErrorState>
      <div v-else-if="preparing !== null" class="stage-message" role="status">
        <h2>Preparing the 3D view</h2>
        <p class="muted">
          The export's file is converted for viewing once; later visits open at once.
        </p>
        <progress aria-label="Preparing" max="100" :value="preparing || undefined" />
      </div>
      <template v-else-if="record?.viewerUrl">
        <ViewerCanvas
          :url="record.viewerUrl"
          :point-size="pointSize"
          :color-mode="colorMode"
          :background="scene.background.value"
          :settings="viewerSettings"
          @loaded="attributes = $event"
        />
        <div v-if="colorMode === 'classification'" class="legend">
          <ClassificationLegend :counts="classCounts" />
        </div>
      </template>
    </div>

    <aside class="aside" aria-label="Export">
      <RouterLink class="button-link back" to="/?view=exports">
        <AppIcon name="map" /> Back to the exports
      </RouterLink>
      <template v-if="record">
        <h1 class="name">{{ record.filename }}</h1>
        <p class="kind">
          <span class="badge">Export</span>
          <span class="badge">Read-only</span>
          <span v-if="orphan" class="badge orphan" data-testid="orphan-badge">Orphan</span>
        </p>
        <p v-if="orphan" class="orphan-note" role="note">
          {{ orphan }}. This file is all that is left of it: it can still be viewed and downloaded
          here.
        </p>
        <dl class="facts">
          <dt>Project</dt>
          <dd>
            {{ record.projectName }}
            <small v-if="record.projectDeleted" class="gone">deleted</small>
          </dd>
          <dt>Site</dt>
          <dd>
            {{ record.siteName }}
            <small v-if="record.siteDeleted" class="gone">deleted</small>
          </dd>
          <dt>Points</dt>
          <dd>{{ formatPointCount(record.pointCount) }}</dd>
          <dt>File</dt>
          <dd>{{ record.format.toUpperCase() }} · {{ formatBytes(record.sizeBytes) }}</dd>
          <dt>CRS</dt>
          <dd>{{ record.crs ?? 'none' }}</dd>
          <dt>Classes</dt>
          <dd>{{ record.classesKept ? formatClassList(record.classesKept) || 'none' : 'all' }}</dd>
          <template v-if="record.layerLabel">
            <dt>Survey</dt>
            <dd>{{ record.layerLabel }}</dd>
          </template>
          <dt>Made</dt>
          <dd>{{ formatDate(record.createdAt) }} by {{ record.createdBy }}</dd>
        </dl>
        <ul v-if="ops.length" class="ops" aria-label="Recipe">
          <li v-for="(op, i) in ops" :key="i">{{ op }}</li>
        </ul>
        <p v-if="record.note" class="note">{{ record.note }}</p>
        <a class="button-link primary" :href="downloadHref(record)" download>
          <AppIcon name="download" /> Download
        </a>

        <fieldset class="display" :disabled="!record.viewerUrl">
          <legend>Display</legend>
          <label>
            Colour
            <select
              :value="colorMode"
              @change="chosenMode = ($event.target as HTMLSelectElement).value as ColorMode"
            >
              <option
                v-for="option in COLOR_MODE_OPTIONS"
                :key="option.value"
                :value="option.value"
                :disabled="unavailable.includes(option.value)"
              >
                {{ option.label }}
              </option>
            </select>
          </label>
          <label>
            Elevation colours
            <select v-model="ramp">
              <option v-for="r in COLOR_RAMPS" :key="r.id" :value="r.id">{{ r.label }}</option>
            </select>
            <span class="ramp" :style="{ background: rampCss(ramp) }" aria-hidden="true" />
          </label>
          <label>
            Point size {{ pointSize }}
            <input v-model.number="pointSize" type="range" min="1" max="6" step="0.5" />
          </label>
          <button type="button" @click="scene.cycle()">
            Background: {{ backgroundOption(scene.background.value).label }}
          </button>
        </fieldset>
      </template>
    </aside>
  </section>
</template>

<style scoped>
.export-viewer {
  display: flex;
  height: 100%;
  min-height: 0;
}
.stage {
  position: relative;
  flex: 1;
  min-width: 0;
  background: #0a0d12;
}
.stage-message {
  display: grid;
  place-content: center;
  gap: var(--space-2);
  height: 100%;
  text-align: center;
}
.legend {
  position: absolute;
  bottom: var(--space-3);
  left: var(--space-3);
}
.aside {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: var(--space-3);
  width: 22rem;
  padding: var(--space-3);
  overflow-y: auto;
  border-left: 1px solid var(--color-border);
  background: var(--color-surface);
}
.back {
  align-self: flex-start;
}
.name {
  margin: 0;
  font-size: var(--text-lg);
  overflow-wrap: anywhere;
}
.kind {
  display: flex;
  gap: var(--space-1);
  margin: 0;
}
.badge {
  padding: 1px 8px;
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  font-size: var(--text-xs);
}
.badge.orphan,
.gone {
  border-color: var(--color-warning);
  color: var(--color-warning);
}
.orphan-note {
  margin: 0;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-warning);
  border-radius: var(--radius);
  background: rgb(227 179 65 / 10%);
  font-size: var(--text-sm);
}
.facts {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 4px var(--space-3);
  margin: 0;
  font-size: var(--text-sm);
}
.facts dt {
  color: var(--color-text-muted);
}
.facts dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.ops {
  margin: 0;
  padding-left: 18px;
  font-size: var(--text-sm);
}
.note {
  margin: 0;
  font-style: italic;
}
.display {
  display: grid;
  gap: var(--space-2);
  margin: 0;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-border);
  border-radius: var(--radius);
}
.display label {
  display: grid;
  gap: 4px;
  font-size: var(--text-sm);
}
.muted {
  color: var(--color-text-muted);
}
.ramp {
  display: block;
  height: 8px;
  border-radius: 999px;
}
</style>
