<script setup lang="ts">
import { annotationExportUrl } from './api'
import AnnotationIcon from './AnnotationIcon.vue'

defineProps<{ projectId: string }>()
</script>

<template>
  <div class="export-links" role="group" aria-label="Export annotations">
    <a
      class="button-link"
      :href="annotationExportUrl(projectId, 'kml')"
      download
      title="KML 2.2 for Google Earth and GIS software (WGS84; at the picked heights, or on the ground without one)"
      data-testid="export-kml"
    >
      <AnnotationIcon name="download" :size="14" />
      Export KML
    </a>
    <a
      class="button-link"
      :href="annotationExportUrl(projectId, 'csv')"
      download
      title="CSV with lon/lat, x/y/z in the stored CRS and one column per attribute"
      data-testid="export-csv"
    >
      <AnnotationIcon name="download" :size="14" />
      Export CSV
    </a>
  </div>
</template>

<style scoped>
.export-links {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.button-link {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  min-height: var(--control-h);
  padding: 0 var(--space-3);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius);
  background: var(--color-surface-raised);
  color: var(--color-text);
  font-weight: 500;
  white-space: nowrap;
}

.button-link:hover {
  background: var(--color-surface-hover);
  color: var(--color-text);
  text-decoration: none;
}
</style>
