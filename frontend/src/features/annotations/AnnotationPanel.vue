<script setup lang="ts">
import { computed, ref } from 'vue'

import AnnotationList from './AnnotationList.vue'
import ExportLinks from './ExportLinks.vue'
import { filterByKind, type KindFilter as Kind } from './filter'
import KindFilter from './KindFilter.vue'
import type { AnnotationStore } from './useAnnotations'

/** The Annotations tab of the map side panel. */
const props = withDefaults(
  defineProps<{
    store: AnnotationStore
    projectId: string
    readonly: boolean
    siteNames?: Record<string, string>
  }>(),
  { siteNames: () => ({}) },
)

const { items, loaded, error, selectedId } = props.store
const kind = ref<Kind>('all')
const shown = computed(() => filterByKind(items.value, kind.value))
</script>

<template>
  <div class="ann-panel">
    <div class="ann-panel-head">
      <ExportLinks :project-id="projectId" />
      <KindFilter v-model="kind" :annotations="items" />
    </div>

    <p v-if="error" class="ann-error" role="alert">
      <span class="error-text">{{ error }}</span>
      <button type="button" class="ghost small" @click="store.reload()">Retry</button>
    </p>
    <p v-else-if="loaded && !items.length" class="empty muted">
      No annotations yet.<template v-if="!readonly">
        Open a site in 3D and use its Annotate tab: the picked point keeps its height.</template
      >
    </p>

    <AnnotationList
      v-if="shown.length"
      :annotations="shown"
      :selected-id="selectedId"
      :can-edit="!readonly"
      :site-names="siteNames"
      @select="
        $event === store.selectedId.value
          ? store.select(null)
          : store.select($event, { focus: true })
      "
      @edit="store.startEdit"
      @remove="store.askDelete"
    />
  </div>
</template>

<style scoped>
.ann-panel {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.ann-panel-head {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: 0 var(--space-4) var(--space-2);
}

.viewer-link {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  align-self: flex-start;
  font-size: var(--text-sm);
}

.ann-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  padding: 0 var(--space-4);
  font-size: var(--text-sm);
}

.empty {
  padding: 0 var(--space-4);
  font-size: var(--text-sm);
}

.small {
  min-height: 1.5rem;
  padding: 0 var(--space-2);
}
</style>
