import { computed, ref, shallowRef, toValue, watch, type MaybeRefOrGetter } from 'vue'

import type { MapApi } from './api'
import { describeMapError, isAbortError } from './errors'
import type { FootprintCollection, FootprintFeature, SiteProperties, TileProperties } from './types'

const EMPTY: FootprintCollection = { type: 'FeatureCollection', features: [] }

/**
 * The footprints of one project. `seed` may give what is already known (the map home has every
 * project's footprints), so the map draws at once while the fresh copy loads.
 */
export function useFootprints(
  api: MapApi,
  projectId: MaybeRefOrGetter<string>,
  seed?: (projectId: string) => FootprintFeature[] | null,
) {
  const collection = shallowRef<FootprintCollection>(EMPTY)
  const loaded = ref(false)
  const loading = ref(false)
  const error = ref<string | null>(null)
  let requestId = 0

  async function reload(): Promise<void> {
    const current = ++requestId
    // No project (the map home before one is chosen): nothing to load.
    if (!toValue(projectId)) {
      collection.value = EMPTY
      loading.value = false
      return
    }
    loading.value = true
    try {
      const result = await api.getFootprints(toValue(projectId))
      if (current !== requestId) return
      collection.value = result
      loaded.value = true
      error.value = null
    } catch (failure) {
      if (current !== requestId || isAbortError(failure)) return
      error.value = describeMapError(failure)
    } finally {
      if (current === requestId) loading.value = false
    }
  }

  watch(
    () => toValue(projectId),
    (id) => {
      const known = id ? seed?.(id) : null
      collection.value = known ? { type: 'FeatureCollection', features: known } : EMPTY
      loaded.value = !!known
      void reload()
    },
    { immediate: true },
  )

  const isKind = <T extends FootprintFeature['properties']>(kind: T['kind']) =>
    collection.value.features
      .map((feature) => feature.properties)
      .filter((properties): properties is T => properties.kind === kind)

  const tiles = computed(() => isKind<TileProperties>('tile'))
  const sites = computed(() => isKind<SiteProperties>('site'))
  const totals = computed(() => ({
    tiles: tiles.value.length,
    points: tiles.value.reduce((sum, tile) => sum + tile.pointCount, 0),
    bytes: tiles.value.reduce((sum, tile) => sum + (tile.sizeBytes ?? 0), 0),
  }))

  return { collection, loaded, loading, error, tiles, sites, totals, reload }
}
