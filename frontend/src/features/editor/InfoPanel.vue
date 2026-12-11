<script setup lang="ts">
import { describeCrs } from '@/features/map/layers'
import MetadataPanel from '@/features/viewer/MetadataPanel.vue'
import { formatPointCount } from '@/features/viewer/formatMetadata'

import type { SizeEstimate, Site } from './api'
import StatusChip from './StatusChip.vue'

import { describeBuildFailure } from '@/shared/apiErrors'

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

function formatDate(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : dateFormat.format(date)
}

withDefaults(
  defineProps<{ site: Site; layerLabel?: string | null; estimate?: SizeEstimate | null }>(),
  { layerLabel: null, estimate: null },
)
</script>

<template>
  <div class="info-panel">
    <section aria-labelledby="info-site">
      <h2 id="info-site">Site</h2>
      <dl class="summary">
        <dt>Name</dt>
        <dd>{{ site.name }}</dd>
        <dt>Status</dt>
        <dd><StatusChip :status="site.status" /></dd>
        <template v-if="site.status === 'failed'">
          <dt>Problem</dt>
          <dd class="error-text">{{ describeBuildFailure(site.error) }}</dd>
        </template>
        <dt>Survey</dt>
        <dd>{{ layerLabel ?? site.layerId }}</dd>
        <dt>CRS</dt>
        <dd>{{ describeCrs(site.crs) }}</dd>
        <dt>Recipe</dt>
        <dd>{{ site.recipe.ops.length }} {{ site.recipe.ops.length === 1 ? 'step' : 'steps' }}</dd>
        <template v-if="site.pointCount !== null">
          <dt>Points</dt>
          <dd>{{ formatPointCount(site.pointCount) }}</dd>
        </template>
        <template v-if="estimate">
          <dt>Estimated size</dt>
          <dd :class="{ 'size-warn': estimate.level !== 'ok' }" data-testid="size-estimate">
            about {{ formatPointCount(estimate.points) }} points from {{ estimate.tiles }}
            {{ estimate.tiles === 1 ? 'tile' : 'tiles' }}, before the recipe
          </dd>
        </template>
        <template v-if="site.tileIds.length">
          <dt>Tiles used</dt>
          <dd>{{ site.tileIds.length }}</dd>
        </template>
        <dt>Created</dt>
        <dd>
          by {{ site.createdBy }}
          <time v-if="site.createdAt" class="muted" :datetime="site.createdAt">
            · {{ formatDate(site.createdAt) }}</time
          >
        </dd>
        <dt>Dataset</dt>
        <dd>{{ site.datasetId ?? 'not built yet' }}</dd>
      </dl>
    </section>

    <MetadataPanel v-if="site.datasetId" :id="site.datasetId" />
    <section v-else aria-label="Metadata">
      <p class="muted">Metadata appears once the site has been built.</p>
    </section>
  </div>
</template>

<style scoped>
.size-warn {
  color: var(--color-warning);
}
.summary {
  display: grid;
  grid-template-columns: max-content minmax(0, 1fr);
  gap: 0;
  margin-top: var(--space-3);
}

.summary dt {
  color: var(--color-text-muted);
}

.summary dd {
  overflow-wrap: anywhere;
}
</style>
