<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'

import { distanceUnit } from '@/features/measure/units'

import { boundsRows, formatPointCount } from './formatMetadata'
import { usePointCloudMetadata } from './usePointCloudMetadata'

const props = defineProps<{ id: string }>()

const { state, pointCloud, error, reload } = usePointCloudMetadata(() => props.id)

const metadata = computed(() => pointCloud.value?.metadata ?? null)
// Metres or degrees when the CRS says so; nothing rather than a guess.
const unit = computed(() => {
  const { label } = distanceUnit(metadata.value?.crs ?? null)
  return label === 'units' ? null : label
})
const rows = computed(() => (metadata.value?.bounds ? boundsRows(metadata.value.bounds) : []))
</script>

<template>
  <section
    class="metadata-panel"
    aria-labelledby="metadata-heading"
    :aria-busy="state === 'loading'"
  >
    <h2 id="metadata-heading">Metadata</h2>

    <p v-if="state === 'loading'" role="status">Loading metadata…</p>

    <div v-else-if="state === 'error'">
      <p role="alert" class="metadata-error">{{ error }}</p>
      <button type="button" @click="reload">Try again</button>
    </div>

    <p v-else-if="state === 'empty'" role="status">
      No metadata is available for this point cloud yet.
    </p>

    <template v-else-if="pointCloud && metadata">
      <dl class="metadata-summary">
        <dt>File</dt>
        <dd>{{ pointCloud.filename }}</dd>
        <template v-if="pointCloud.sourceId">
          <dt>Cropped from</dt>
          <dd>
            <RouterLink :to="`/viewer/${pointCloud.sourceId}`">{{
              pointCloud.sourceId
            }}</RouterLink>
          </dd>
        </template>
        <dt>Points</dt>
        <dd>
          {{
            metadata.pointCount === null ? 'Not available' : formatPointCount(metadata.pointCount)
          }}
        </dd>
        <dt>CRS</dt>
        <dd>{{ metadata.crs ?? 'Not available' }}</dd>
      </dl>

      <table v-if="rows.length > 0" class="metadata-bounds">
        <caption>
          Bounds<template v-if="unit"> ({{ unit }})</template>
        </caption>
        <thead>
          <tr>
            <th scope="col">Axis</th>
            <th scope="col">Min</th>
            <th scope="col">Max</th>
            <th scope="col">Extent</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.axis">
            <th scope="row">{{ row.axis }}</th>
            <td>{{ row.min }}</td>
            <td>{{ row.max }}</td>
            <td>{{ row.extent }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">Bounds: Not available</p>
    </template>
  </section>
</template>

<style scoped>
.metadata-panel h2 {
  margin-bottom: var(--space-3);
}

.metadata-summary {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: 0;
}

.metadata-summary dt {
  color: var(--color-text-muted);
}

.metadata-summary dd {
  overflow-wrap: anywhere;
}

.metadata-bounds {
  width: 100%;
  margin-top: var(--space-4);
  border-collapse: collapse;
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
}

.metadata-bounds caption {
  margin-bottom: var(--space-2);
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-weight: 600;
  letter-spacing: 0.06em;
  text-align: left;
  text-transform: uppercase;
}

.metadata-bounds th,
.metadata-bounds td {
  padding: var(--space-1) var(--space-2);
  border-bottom: 1px solid var(--color-border);
  text-align: right;
}

.metadata-bounds thead th {
  color: var(--color-text-muted);
  font-weight: 500;
}

.metadata-bounds th[scope='row'],
.metadata-bounds th[scope='col']:first-child {
  padding-left: 0;
  text-align: left;
}

.metadata-bounds td:last-child,
.metadata-bounds th:last-child {
  padding-right: 0;
}

.metadata-error {
  margin-bottom: var(--space-2);
  color: var(--color-danger);
}
</style>
