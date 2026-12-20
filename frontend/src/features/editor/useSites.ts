import { onScopeDispose, ref, toValue, watch, type MaybeRefOrGetter } from 'vue'

import { ApiError } from '@/shared/http'

import { listSites, type Site } from './api'

export type SitesState = 'loading' | 'ready' | 'error'

const NETWORK = 'Could not reach the server. Check your connection and try again.'

function messageFor(caught: unknown): string {
  if (caught instanceof ApiError && caught.status === 0) return NETWORK
  if (caught instanceof ApiError && caught.status === 404) return 'This project was not found.'
  return 'The sites could not be loaded. Please try again.'
}

/** The sites of one project, for the tab strip. `reload` keeps the old list on screen while it runs. */
export function useSites(projectId: MaybeRefOrGetter<string>, load: typeof listSites = listSites) {
  const state = ref<SitesState>('loading')
  const sites = ref<Site[]>([])
  const error = ref<string | null>(null)
  let controller: AbortController | null = null

  async function reload(): Promise<void> {
    controller?.abort()
    const current = new AbortController()
    controller = current
    error.value = null
    try {
      const result = await load(toValue(projectId), current.signal)
      if (current.signal.aborted) return
      sites.value = result
      state.value = 'ready'
    } catch (caught) {
      if (current.signal.aborted) return
      error.value = messageFor(caught)
      state.value = 'error'
    }
  }

  /** Put a fresher copy of one site into the list without asking for the others. */
  function replace(site: Site): void {
    sites.value = sites.value.map((item) => (item.id === site.id ? site : item))
  }

  watch(
    () => toValue(projectId),
    () => {
      state.value = 'loading'
      sites.value = []
      void reload()
    },
    { immediate: true },
  )
  onScopeDispose(() => controller?.abort())

  return { state, sites, error, reload, replace }
}
