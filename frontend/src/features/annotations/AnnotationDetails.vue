<script setup lang="ts">
import { computed } from 'vue'

import { useAuth } from '@/features/auth/useAuth'
import MapIcon from '@/features/map/MapIcon.vue'

import type { Annotation } from './api'
import { formatDate, formatLonLat, formatXy, formatZ, kindLabel, measurementRows } from './format'
import { formatAttributeValue } from './form'

const props = withDefaults(
  defineProps<{
    annotation: Annotation
    canEdit?: boolean
    headingLevel?: 2 | 3
    /** The name of the annotation's site, when the page knows it (the id is shown otherwise). */
    siteName?: string | null
  }>(),
  { canEdit: false, headingLevel: 3, siteName: null },
)
const emit = defineEmits<{ edit: [id: string]; remove: [id: string]; close: [] }>()
// Editors see Edit and Delete before they press Edit, switched off with the reason.
const auth = useAuth()
const shown = computed(() => props.canEdit || auth.isEditor.value)
const why = computed(() => (props.canEdit ? undefined : 'Press Edit (project or site) first'))

const attributes = computed(() => Object.entries(props.annotation.attributes))
const measured = computed(() => measurementRows(props.annotation))
const shape = computed(() => props.annotation.kind !== 'point')
const edited = computed(
  () => props.annotation.updatedAt && props.annotation.updatedAt !== props.annotation.createdAt,
)
</script>

<template>
  <article class="ann-details" :data-annotation="annotation.id">
    <component :is="`h${headingLevel}`" class="ann-title">{{ annotation.title }}</component>
    <p v-if="annotation.note" class="ann-note">{{ annotation.note }}</p>
    <p v-else class="ann-note muted">No note.</p>

    <template v-if="measured.length">
      <h4 class="ann-subhead">{{ kindLabel(annotation.kind) }} measurement</h4>
      <dl class="ann-facts ann-measure" data-testid="annotation-measurements">
        <template v-for="[label, value] in measured" :key="label">
          <dt>{{ label }}</dt>
          <dd class="mono">{{ value }}</dd>
        </template>
      </dl>
    </template>

    <dl class="ann-facts">
      <dt>{{ shape ? 'Start lon, lat' : 'Lon, lat' }}</dt>
      <dd class="mono">
        {{ formatLonLat(annotation.lon, annotation.lat) }} <span class="muted">WGS84</span>
      </dd>
      <dt>{{ shape ? 'Start x, y' : 'x, y' }}</dt>
      <dd class="mono">
        {{ formatXy(annotation) }} <span class="muted">{{ annotation.crs }}</span>
      </dd>
      <dt>z</dt>
      <dd class="mono">
        <template v-if="annotation.z === null"><span class="muted">not set</span></template>
        <template v-else
          >{{ formatZ(annotation.z) }} m
          <span class="muted" title="The height datum of the survey (no conversion)"
            >survey height</span
          ></template
        >
      </dd>
      <template v-if="annotation.siteId">
        <dt>Site</dt>
        <dd>
          <span class="ann-site" :class="{ named: siteName }" data-testid="annotation-site">{{
            siteName ?? annotation.siteId
          }}</span>
        </dd>
      </template>
    </dl>

    <template v-if="attributes.length">
      <h4 class="ann-subhead">Attributes</h4>
      <dl class="ann-facts ann-attributes">
        <template v-for="[key, value] in attributes" :key="key">
          <dt :title="key">{{ key }}</dt>
          <dd :class="{ muted: value === null }">
            {{ value === null ? '—' : formatAttributeValue(value) }}
          </dd>
        </template>
      </dl>
    </template>

    <p class="ann-meta muted">
      Added by {{ annotation.createdBy || 'unknown' }} ·
      <time :datetime="annotation.createdAt">{{ formatDate(annotation.createdAt) }}</time>
      <template v-if="edited">
        · edited
        <time :datetime="annotation.updatedAt">{{ formatDate(annotation.updatedAt) }}</time>
      </template>
    </p>

    <div class="ann-actions">
      <button
        type="button"
        class="small"
        title="Unselect this annotation (Esc)"
        @click="emit('close')"
      >
        <MapIcon name="close" :size="14" />
        Unselect
      </button>
      <button
        v-if="shown"
        type="button"
        class="small"
        :disabled="!canEdit"
        :title="why"
        @click="emit('edit', annotation.id)"
      >
        <MapIcon name="pencil" :size="14" />
        Edit
      </button>
      <button
        v-if="shown"
        type="button"
        class="small ghost danger-text"
        :disabled="!canEdit"
        :title="why"
        @click="emit('remove', annotation.id)"
      >
        <MapIcon name="trash" :size="14" />
        Delete
      </button>
    </div>
  </article>
</template>

<style scoped>
.ann-details {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  min-width: 0;
  color: var(--color-text);
  font-size: var(--text-sm);
}

.ann-title {
  font-size: var(--text-lg);
  overflow-wrap: anywhere;
}

.ann-note {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.ann-facts {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: 2px var(--space-3);
}

.ann-facts dt {
  max-width: 10rem;
  overflow: hidden;
  color: var(--color-text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ann-facts dd {
  overflow-wrap: anywhere;
}

.mono {
  font-family: var(--font-mono);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
  line-height: 1.6;
}

.ann-subhead {
  margin: 0;
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
}

.ann-site {
  padding: 0 var(--space-2);
  border: 1px solid var(--color-accent);
  border-radius: 999px;
  color: var(--color-accent);
  font-family: var(--font-mono);
  font-size: var(--text-xs);
}

.ann-site.named {
  font-family: inherit;
}

.ann-meta {
  font-size: var(--text-xs);
}

.ann-actions {
  display: flex;
  gap: var(--space-2);
}

.small {
  min-height: 1.75rem;
  padding: 0 var(--space-2);
  font-size: var(--text-sm);
}

.danger-text {
  color: var(--color-danger);
}
</style>
