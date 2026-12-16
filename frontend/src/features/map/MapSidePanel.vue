<script lang="ts">
export type MapPanelTab = 'projects' | 'tiles' | 'sites' | 'annotations' | 'exports' | 'inspect'
</script>

<script setup lang="ts">
import { computed, reactive } from 'vue'

import { formatArea, formatBytes, formatPointCount } from './format'
import { describeCrs, type LayerGroup } from './layers'
import MapIcon from './MapIcon.vue'
import type { SiteProperties, SiteStatus } from './types'

const tab = defineModel<MapPanelTab>('tab', { default: 'tiles' })

const props = defineProps<{
  groups: LayerGroup[]
  activeId: string | null
  notice: string | null
  sites: SiteProperties[]
  readonly: boolean
  highlightId: string | null
  loaded: boolean
  annotationCount?: number
  /** The tabs shown, in order; the home map adds projects, exports and inspect. */
  tabs?: MapPanelTab[]
  /** Counts of the extra tabs. */
  extraCounts?: Partial<Record<MapPanelTab, number>>
  /** No project is open: the project tabs ask for one. */
  noProject?: boolean
  wide?: boolean
  /** Make site on each tile: off (viewers), shown but disabled (editor not editing), on. */
  tileSite?: 'off' | 'disabled' | 'on'
  /** Inside another panel: no width, border or footer of its own. */
  embedded?: boolean
}>()

const emit = defineEmits<{
  focus: [id: string]
  'select-layer': [layerId: string]
  open: [siteId: string]
  rename: [siteId: string]
  remove: [siteId: string]
  'tile-site': [tileId: string]
  'copy-site': [siteId: string]
  'remove-tile': [tileId: string]
  hover: [id: string | null]
}>()

const LABELS: Record<MapPanelTab, string> = {
  projects: 'Projects',
  tiles: 'Tiles',
  sites: 'Sites',
  annotations: 'Annotations',
  exports: 'Exports',
  inspect: 'Inspect',
}
const TABS = computed(() =>
  (props.tabs ?? (['tiles', 'sites', 'annotations'] as MapPanelTab[])).map((id) => ({
    id,
    label: LABELS[id],
  })),
)

const STATUS_LABELS: Record<SiteStatus, string> = {
  empty: 'Not built',
  building: 'Building',
  ready: 'Ready',
  stale: 'Needs rebuild',
  failed: 'Failed',
}

const layerLabels = computed(() => new Map(props.groups.map((group) => [group.id, group.label])))
const layerLabel = (id: string | null) => (id ? (layerLabels.value.get(id) ?? id) : 'unknown')
/** Sites of another survey than the active one are listed after the others, muted. */
const isOtherLayer = (site: SiteProperties) =>
  props.activeId !== null && site.layerId !== null && site.layerId !== props.activeId
const orderedSites = computed(() => [
  ...props.sites.filter((site) => !isOtherLayer(site)),
  ...props.sites.filter(isOtherLayer),
])

const tileCount = computed(() => props.groups.reduce((sum, group) => sum + group.tiles.length, 0))
const counts = computed<Partial<Record<MapPanelTab, number>>>(() => ({
  ...props.extraCounts,
  tiles: tileCount.value,
  sites: props.sites.length,
  annotations: props.annotationCount ?? 0,
}))
const active = computed(() => props.groups.find((group) => group.id === props.activeId) ?? null)

// The active survey is open until the person opens or closes a survey themselves.
const toggled = reactive(new Map<string, boolean>())
const isOpen = (group: LayerGroup) => toggled.get(group.id) ?? group.id === props.activeId
const toggle = (group: LayerGroup) => toggled.set(group.id, !isOpen(group))
</script>

<template>
  <aside class="side-panel" :class="{ wide, embedded, many: TABS.length > 4 }">
    <div class="tabs" role="tablist" aria-label="Map contents">
      <button
        v-for="item in TABS"
        :id="`map-tab-${item.id}`"
        :key="item.id"
        type="button"
        role="tab"
        class="tab"
        :aria-selected="tab === item.id"
        :aria-controls="`map-tabpanel-${item.id}`"
        :tabindex="tab === item.id ? 0 : -1"
        @click="tab = item.id"
      >
        {{ item.label }}
        <span v-if="counts[item.id] !== undefined" class="count">{{ counts[item.id] }}</span>
      </button>
    </div>

    <div
      id="map-tabpanel-tiles"
      role="tabpanel"
      class="tab-panel"
      aria-labelledby="map-tab-tiles"
      :hidden="tab !== 'tiles'"
    >
      <p v-if="noProject" class="empty muted">
        Open a project (Projects tab, or click its tiles on the map) to see its surveys and tiles.
      </p>
      <p v-if="notice" class="layer-notice" data-testid="layer-notice" role="status">
        {{ notice }}
      </p>
      <p v-if="active" class="totals muted" data-testid="active-totals">
        <template v-if="groups.length > 1">Active survey: </template>
        <span>{{ active.tileCount }} {{ active.tileCount === 1 ? 'tile' : 'tiles' }}</span>
        · <span>{{ formatPointCount(active.pointCount) }} points</span>
        <template v-if="active.bytes > 0">
          · <span>{{ formatBytes(active.bytes) }}</span></template
        >
        <template v-if="active.areaKm2 > 0">
          · <span>{{ formatArea(active.areaKm2) }}</span></template
        >
      </p>
      <p v-else-if="loaded" class="empty muted">
        No tiles yet.<template v-if="!readonly">
          Use Add tiles to upload a folder of LAS or LAZ files.</template
        >
      </p>

      <ul v-if="groups.length" class="layers" aria-label="Surveys">
        <li
          v-for="group in groups"
          :key="group.id"
          class="layer"
          :class="{ current: group.id === activeId }"
          :data-testid="`layer-${group.id}`"
        >
          <div class="layer-head">
            <button
              type="button"
              class="ghost chevron"
              :class="{ open: isOpen(group) }"
              :aria-expanded="isOpen(group)"
              :aria-controls="`layer-tiles-${group.id}`"
              :aria-label="`${isOpen(group) ? 'Hide' : 'Show'} the tiles of ${group.label}`"
              @click="toggle(group)"
            >
              <MapIcon name="chevron" :size="14" />
            </button>
            <button
              type="button"
              class="layer-select"
              :title="`Use ${group.label} and zoom to it`"
              :aria-current="group.id === activeId ? 'true' : undefined"
              @click="emit('select-layer', group.id)"
            >
              <span class="layer-name">{{ group.label }}</span>
              <span class="badges">
                <span v-if="group.id === activeId" class="badge active-badge">Active</span>
                <span v-if="group.isDefault" class="badge">Default</span>
              </span>
            </button>
          </div>
          <p class="layer-meta muted">
            {{ group.tileCount }} {{ group.tileCount === 1 ? 'tile' : 'tiles' }} ·
            {{ formatPointCount(group.pointCount) }} points · {{ describeCrs(group.crs)
            }}<template v-if="group.areaKm2 > 0"> · {{ formatArea(group.areaKm2) }}</template>
          </p>
          <p v-if="group.overlapsLabels.length || group.crsDiffers" class="chips">
            <span
              v-if="group.overlapsLabels.length"
              class="chip-warn"
              :title="`Its tiles cover the same ground as tiles of ${group.overlapsLabels.join(', ')}`"
              >Overlaps another survey</span
            >
            <span
              v-if="group.crsDiffers"
              class="chip-crs"
              title="Its CRS differs from the project CRS: only sites drawn on this survey use its tiles"
              >CRS differs</span
            >
          </p>
          <ul
            v-show="isOpen(group)"
            :id="`layer-tiles-${group.id}`"
            class="items"
            :aria-label="`Tiles of ${group.label}`"
          >
            <li
              v-for="tile in group.tiles"
              :key="tile.id"
              class="item"
              :class="{ highlighted: highlightId === tile.id }"
              @mouseenter="emit('hover', tile.id)"
              @mouseleave="emit('hover', null)"
            >
              <button type="button" class="row" :title="tile.name" @click="emit('focus', tile.id)">
                <span class="name">{{ tile.name }}</span>
                <span class="meta muted">
                  {{ formatPointCount(tile.pointCount) }} points<template
                    v-if="tile.sizeBytes != null"
                  >
                    · {{ formatBytes(tile.sizeBytes) }}</template
                  >
                </span>
              </button>
              <button
                v-if="(tileSite ?? (readonly ? 'off' : 'on')) !== 'off'"
                type="button"
                class="tile-site"
                :disabled="tileSite === 'disabled'"
                :title="
                  tileSite === 'disabled'
                    ? 'Press Edit first to make a site of this tile'
                    : 'Make a site of exactly this tile'
                "
                @click="emit('tile-site', tile.id)"
              >
                Make site
              </button>
              <button
                v-if="(tileSite ?? (readonly ? 'off' : 'on')) !== 'off'"
                type="button"
                class="ghost small icon-only tile-remove"
                :disabled="tileSite === 'disabled'"
                :aria-label="`Delete ${tile.name}`"
                :title="tileSite === 'disabled' ? 'Press Edit first' : `Delete ${tile.name}`"
                @click="emit('remove-tile', tile.id)"
              >
                <MapIcon name="trash" :size="14" />
              </button>
            </li>
          </ul>
        </li>
      </ul>
    </div>

    <div
      id="map-tabpanel-sites"
      role="tabpanel"
      class="tab-panel"
      aria-labelledby="map-tab-sites"
      :hidden="tab !== 'sites'"
    >
      <p v-if="noProject" class="empty muted">Open a project to see and draw its sites.</p>
      <p v-else-if="!sites.length && loaded" class="empty muted">
        No sites yet.<template v-if="!readonly">
          Use Draw site, then click two opposite corners on the map.</template
        >
      </p>
      <ul v-if="sites.length" class="items" aria-label="Sites">
        <li
          v-for="site in orderedSites"
          :key="site.id"
          class="item site"
          :class="{ highlighted: highlightId === site.id, muted: isOtherLayer(site) }"
          :data-testid="`site-${site.id}`"
          @mouseenter="emit('hover', site.id)"
          @mouseleave="emit('hover', null)"
        >
          <button type="button" class="row" :title="site.name" @click="emit('focus', site.id)">
            <span class="name">{{ site.name }}</span>
            <span class="meta">
              <span class="status" :class="site.status">{{ STATUS_LABELS[site.status] }}</span>
              <span v-if="site.pointCount !== null" class="muted"
                >{{ formatPointCount(site.pointCount) }} points</span
              >
            </span>
            <span v-if="isOtherLayer(site)" class="site-layer muted">
              Survey {{ layerLabel(site.layerId) }} (not the active one)
            </span>
          </button>
          <div class="actions">
            <button
              type="button"
              class="primary small open-3d"
              :aria-label="`Open ${site.name} in 3D`"
              :title="`Open ${site.name} in the 3D editor`"
              @click="emit('open', site.id)"
            >
              <MapIcon name="cube" :size="14" /> Open in 3D
            </button>
            <button
              v-if="isOtherLayer(site) && tileSite && tileSite !== 'off'"
              type="button"
              class="ghost small"
              :disabled="tileSite === 'disabled'"
              :title="
                tileSite === 'disabled'
                  ? 'Press Edit first'
                  : 'A new site with the same box, built from the active survey'
              "
              @click="emit('copy-site', site.id)"
            >
              <MapIcon name="files" :size="14" /> Copy to active survey
            </button>
            <template v-if="!readonly">
              <button
                type="button"
                class="ghost small icon-only"
                :aria-label="`Rename ${site.name}`"
                :title="`Rename ${site.name}`"
                @click="emit('rename', site.id)"
              >
                <MapIcon name="pencil" :size="14" />
              </button>
              <button
                type="button"
                class="ghost small icon-only"
                :aria-label="`Delete ${site.name}`"
                :title="`Delete ${site.name}`"
                @click="emit('remove', site.id)"
              >
                <MapIcon name="trash" :size="14" />
              </button>
            </template>
          </div>
        </li>
      </ul>
    </div>

    <div
      id="map-tabpanel-annotations"
      role="tabpanel"
      class="tab-panel"
      aria-labelledby="map-tab-annotations"
      :hidden="tab !== 'annotations'"
    >
      <p v-if="noProject" class="empty muted">Open a project to see and add its annotations.</p>
      <slot v-else name="annotations" />
    </div>

    <div
      v-for="extra in ['projects', 'exports', 'inspect'] as const"
      :id="`map-tabpanel-${extra}`"
      :key="extra"
      role="tabpanel"
      class="tab-panel extra"
      :aria-labelledby="`map-tab-${extra}`"
      :hidden="tab !== extra"
    >
      <slot :name="extra" />
    </div>

    <p v-if="!embedded" class="note muted">
      Base maps load from third-party servers (OpenStreetMap and Esri), which can see the area you
      are viewing.
    </p>
  </aside>
</template>

<style scoped>
.tile-site {
  flex: none;
  align-self: center;
  margin-right: var(--space-2);
  min-height: 1.75rem;
  padding: 0 var(--space-2);
  font-size: var(--text-xs);
}

.side-panel.embedded {
  width: auto;
  flex: 1;
  border-left: 0;
}

.side-panel.embedded .tabs {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.side-panel.embedded .tab {
  gap: 4px;
  padding: 0 2px;
  font-size: var(--text-sm);
}

.side-panel.wide {
  width: min(56rem, 70vw);
}

.side-panel.many .tabs {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
}

.tab-panel.extra {
  padding: var(--space-3);
}

.side-panel {
  display: flex;
  flex-direction: column;
  width: var(--panel-w);
  transition: width 0.15s;
  min-height: 0;
  border-left: 1px solid var(--color-border);
  background: var(--color-surface);
}

.tabs {
  display: flex;
  flex: none;
  border-bottom: 1px solid var(--color-border);
}

.tab {
  flex: 1;
  min-height: 2.5rem;
  padding: 0 var(--space-2);
  border: 0;
  border-bottom: 2px solid transparent;
  border-radius: 0;
  background: transparent;
  color: var(--color-text-muted);
}

.tab:hover {
  background: var(--color-surface-raised);
  color: var(--color-text);
}

.tab[aria-selected='true'] {
  border-bottom-color: var(--color-accent);
  color: var(--color-text);
}

.count {
  min-width: 1.25rem;
  padding: 0 var(--space-1);
  border-radius: 999px;
  background: var(--color-surface-hover);
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
  line-height: 1.25rem;
  text-align: center;
}

.tab-panel {
  flex: 1 1 auto;
  min-height: 0;
  padding: var(--space-3) 0;
  overflow-y: auto;
}

.totals span {
  white-space: nowrap;
}

.totals,
.empty {
  padding: 0 var(--space-4) var(--space-2);
  font-size: var(--text-sm);
}

.layers,
.items {
  padding: 0;
  list-style: none;
}

.layer-notice {
  margin: 0 var(--space-3) var(--space-2);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-warning);
  border-radius: var(--radius);
  background: rgb(227 179 65 / 8%);
  font-size: var(--text-sm);
}

.layer {
  padding-bottom: var(--space-2);
  border-top: 1px solid var(--color-border);
  border-left: 3px solid transparent;
}

.layer.current {
  border-left-color: #ffd24a;
}

.layer-head {
  display: flex;
  align-items: center;
  padding: var(--space-1) var(--space-2) 0 var(--space-1);
}

.chevron {
  min-width: 1.75rem;
  min-height: 1.75rem;
  padding: 0;
}

.chevron :deep(.icon) {
  transition: transform 0.12s;
}

.chevron.open :deep(.icon) {
  transform: rotate(90deg);
}

.layer-select {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-start;
  gap: var(--space-1) var(--space-2);
  min-width: 0;
  min-height: 1.75rem;
  padding: var(--space-1) var(--space-2);
  border: 0;
  background: transparent;
  text-align: left;
  white-space: normal;
}

.layer-select:hover {
  background: var(--color-surface-raised);
}

.layer-name {
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  font-weight: 600;
  overflow-wrap: anywhere;
}

.badges {
  display: inline-flex;
  gap: var(--space-1);
}

.badge {
  padding: 0 var(--space-2);
  border: 1px solid var(--color-border-strong);
  border-radius: 999px;
  color: var(--color-text-muted);
  font-size: var(--text-xs);
  font-weight: 600;
  line-height: 1.25rem;
}

.active-badge {
  border-color: #ffd24a;
  background: #ffd24a;
  color: #231a00;
}

.layer-meta,
.chips {
  margin: 0;
  padding: 0 var(--space-4) 0 2.25rem;
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  padding-top: var(--space-1);
}

.chip-warn,
.chip-crs {
  padding: 0 var(--space-2);
  border: 1px solid;
  border-radius: 999px;
  font-size: var(--text-xs);
  font-weight: 600;
  line-height: 1.25rem;
}

.chip-warn {
  border-color: var(--color-warning);
  color: var(--color-warning);
}

.chip-crs {
  border-color: #ff8a3d;
  color: #ff8a3d;
}

.layer .items {
  margin-top: var(--space-1);
}

.item {
  display: flex;
  align-items: center;
  border-left: 3px solid transparent;
}

.item.highlighted,
.item:hover {
  background: var(--color-surface-raised);
}

.item.highlighted {
  border-left-color: var(--color-accent);
}

.row {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: flex-start;
  gap: 0;
  min-width: 0;
  min-height: 0;
  padding: var(--space-2) var(--space-4) var(--space-2) calc(var(--space-4) - 3px);
  border: 0;
  border-radius: 0;
  background: transparent;
  text-align: left;
  white-space: normal;
}

.row:hover:not(:disabled) {
  background: transparent;
}

.name {
  max-width: 100%;
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  line-height: 1.3;
  overflow-wrap: anywhere;
}

.site .name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.site .name {
  font-family: var(--font-sans);
  font-size: var(--text-md);
  font-weight: 500;
}

.meta {
  font-size: var(--text-xs);
  font-variant-numeric: tabular-nums;
}

.site .meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin-top: 2px;
}

.site.muted .name,
.site.muted .status {
  opacity: 0.6;
}

.site-layer {
  font-size: var(--text-xs);
  overflow-wrap: anywhere;
}

.status {
  padding: 0 var(--space-2);
  border: 1px dashed currentcolor;
  border-radius: 999px;
  color: var(--status-empty);
}

.status.building {
  border-style: solid;
  color: var(--status-building);
}

.status.ready {
  border-style: solid;
  background: rgb(47 129 247 / 20%);
  color: var(--status-ready);
}

.status.stale {
  border-style: solid;
  color: var(--status-stale);
}

.status.failed {
  border-style: solid;
  background: rgb(240 68 56 / 16%);
  color: var(--status-failed);
}

.actions {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: center;
  gap: var(--space-1);
  max-width: 55%;
  padding-right: var(--space-2);
}

.open-3d {
  font-weight: 600;
}

.small {
  min-height: 1.75rem;
  padding: 0 var(--space-2);
  font-size: var(--text-sm);
}

.icon-only {
  min-width: 1.75rem;
  padding: 0;
}

.note {
  flex: none;
  padding: var(--space-3) var(--space-4);
  border-top: 1px solid var(--color-border);
  font-size: var(--text-xs);
}

@media (max-width: 899px) {
  .side-panel:not(.embedded) {
    position: absolute;
    right: 0;
    bottom: 0;
    left: 0;
    z-index: 500;
    width: auto;
    max-height: min(55%, 26rem);
    border-top: 1px solid var(--color-border-strong);
    border-left: 0;
    box-shadow: 0 -8px 24px rgb(0 0 0 / 45%);
  }
}
</style>
