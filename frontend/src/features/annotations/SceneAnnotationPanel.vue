<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'

import MapIcon from '@/features/map/MapIcon.vue'

import AnnotationIcon from './AnnotationIcon.vue'
import AnnotationList from './AnnotationList.vue'
import ExportLinks from './ExportLinks.vue'
import { filterByKind, type KindFilter as Kind } from './filter'
import KindFilter from './KindFilter.vue'
import type { ScenePlacement } from './scene'
import type { AnnotationStore } from './useAnnotations'
import type { SceneAnnotate } from './useSceneAnnotate'

/** The Annotate tab of the 3D editor: add by picking, the annotations of this site, go to. */
const props = withDefaults(
  defineProps<{
    store: AnnotationStore
    annotate: SceneAnnotate
    projectId: string
    placements: readonly ScenePlacement[]
    /** Annotations of the project that are not in this site (or in another CRS). */
    outside: number
    readonly: boolean
    /** False until the cloud is on screen: there is nothing to pick before. */
    canPick: boolean
    /** An editor who has not pressed Edit: the tool shows, switched off. */
    editor?: boolean
  }>(),
  {},
)

const { loaded, error, selectedId } = props.store
const { adding } = props.annotate

const all = computed(() => props.placements.map((placement) => placement.annotation))
const kind = ref<Kind>('all')
const annotations = computed(() => filterByKind(all.value, kind.value))
const noHeight = computed(
  () => new Set(props.placements.filter((p) => !p.heightKnown).map((p) => p.annotation.id)),
)

function toggle(): void {
  if (adding.value) props.annotate.cancel()
  else props.annotate.start()
}
</script>

<template>
  <div class="scene-ann-panel">
    <section aria-labelledby="scene-ann-add">
      <h2 id="scene-ann-add">Annotate</h2>
      <template v-if="!readonly || editor">
        <button
          type="button"
          :aria-pressed="adding"
          :disabled="readonly || !canPick"
          :title="readonly ? 'Press Edit first' : undefined"
          data-testid="annotate-3d"
          @click="toggle"
        >
          <MapIcon :name="adding ? 'close' : 'plus'" :size="14" />
          {{ adding ? 'Cancel picking' : 'Add in 3D' }}
          <kbd>N</kbd>
        </button>
        <p v-if="readonly" class="muted hint">Press Edit (top of this panel) to add annotations.</p>
        <p v-else class="muted hint">
          Then click a point of the cloud. The annotation keeps its x, y, z in the site's CRS and
          shows on the map too.
        </p>
      </template>
      <p v-else class="muted hint">View only: the pins show the annotations of this site.</p>
    </section>

    <section aria-labelledby="scene-ann-list">
      <h2 id="scene-ann-list">In this site ({{ placements.length }})</h2>
      <p v-if="error" class="ann-error" role="alert">
        <span class="error-text">{{ error }}</span>
        <button type="button" class="ghost" @click="store.reload()">Retry</button>
      </p>
      <p v-else-if="loaded && !placements.length" class="muted hint">
        No annotation inside this site yet.
      </p>
      <p v-if="placements.length" class="muted hint">Select one to fly to it.</p>
      <KindFilter v-model="kind" :annotations="all" />
      <AnnotationList
        v-if="placements.length"
        class="list"
        :annotations="annotations"
        :selected-id="selectedId"
        :can-edit="!readonly"
        :show-site="false"
        select-verb="Go to"
        @select="
          $event === store.selectedId.value
            ? store.select(null)
            : store.select($event, { focus: true })
        "
        @edit="store.startEdit"
        @remove="store.askDelete"
      >
        <template #extra="{ annotation }">
          <span v-if="noHeight.has(annotation.id)" class="no-height">no height</span>
        </template>
      </AnnotationList>
      <p v-if="outside > 0" class="muted hint" data-testid="annotations-outside">
        {{ outside }} more {{ outside === 1 ? 'annotation is' : 'annotations are' }} outside this
        site:
        <RouterLink :to="{ path: '/', query: { project: projectId, tab: 'annotations' } }"
          >see the map</RouterLink
        >.
      </p>
    </section>

    <section aria-labelledby="scene-ann-export">
      <h2 id="scene-ann-export">Export</h2>
      <ExportLinks :project-id="projectId" />
      <RouterLink
        class="viewer-link"
        :to="{ path: '/', query: { project: projectId, tab: 'annotations' } }"
      >
        <AnnotationIcon name="map" :size="14" />
        All annotations of the project on the map
      </RouterLink>
    </section>
  </div>
</template>

<style scoped>
.scene-ann-panel {
  display: flex;
  flex-direction: column;
}

section {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-2);
}

.hint {
  font-size: var(--text-sm);
}

kbd {
  padding: 0 var(--space-1);
  border: 1px solid currentcolor;
  border-radius: var(--radius-sm);
  font: var(--text-xs) var(--font-mono);
  opacity: 0.7;
}

.list {
  align-self: stretch;
  margin: 0 calc(-1 * var(--space-4));
}

.no-height {
  margin-left: var(--space-1);
  color: var(--color-warning);
}

.ann-error {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-sm);
}

.viewer-link {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  font-size: var(--text-sm);
}
</style>
