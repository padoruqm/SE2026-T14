import {
  computed,
  getCurrentScope,
  onScopeDispose,
  readonly,
  ref,
  shallowRef,
  toValue,
  watch,
  type MaybeRefOrGetter,
  type Ref,
} from 'vue'

import { describeApiError, isApiErrorLike } from '@/shared/apiErrors'
import { apiFetch } from '@/shared/http'

import { emptyRecipe, parseRecipe, validateRecipe, type Recipe } from './recipe'

export type SaveState = 'idle' | 'saving' | 'saved' | 'error'

/**
 * The parts of `GET /api/sites/{id}` and `PATCH /api/sites/{id}` these panels use. Both
 * answer the whole site; the editor page takes the rest from `lastSaved`.
 */
export interface SiteRecipeResponse {
  id?: string
  status?: string
  recipe?: unknown
}

export interface RecipeApi {
  load(siteId: string, signal?: AbortSignal): Promise<SiteRecipeResponse>
  save(siteId: string, recipe: Recipe): Promise<SiteRecipeResponse>
}

const sitePath = (siteId: string) => `/api/sites/${encodeURIComponent(siteId)}`

export const httpRecipeApi: RecipeApi = {
  load: (siteId, signal) => apiFetch<SiteRecipeResponse>(sitePath(siteId), { signal }),
  save: (siteId, recipe) =>
    apiFetch<SiteRecipeResponse>(sitePath(siteId), { method: 'PATCH', body: { recipe } }),
}

export const SAVE_DEBOUNCE_MS = 400

export interface RecipeStoreOptions {
  api?: RecipeApi
  debounceMs?: number
}

export interface RecipeStore {
  readonly siteId: string
  recipe: Readonly<Ref<Recipe>>
  /** The site status the server last reported ("stale" after a save). */
  status: Readonly<Ref<string | null>>
  loaded: Readonly<Ref<boolean>>
  loading: Readonly<Ref<boolean>>
  saveState: Readonly<Ref<SaveState>>
  /** The server's answer to the last accepted PATCH (the whole site), null before one. */
  lastSaved: Readonly<Ref<SiteRecipeResponse | null>>
  /** The last load or save problem, in words for the person editing. */
  error: Readonly<Ref<string | null>>
  /** Replace the recipe with what `change` returns. Returns false when the result is not valid. */
  update(change: (recipe: Recipe) => Recipe): boolean
  /**
   * Send pending edits now. Resolves false when a save made by this call failed (the store
   * then shows the last saved recipe and `error` says why), true otherwise.
   */
  flush(): Promise<boolean>
  reload(): Promise<void>
  clearError(): void
  /** Stop timers and ignore any answer still in flight. */
  dispose(): void
}

function messageOf(error: unknown, fallback: string): string {
  if (isApiErrorLike(error)) return describeApiError(error, { subject: 'recipe', fallback })
  return error instanceof Error && error.message ? error.message : fallback
}

/**
 * The recipe of one site, loaded once and saved after edits. The screen shows the
 * edit at once (optimistic); the PATCH follows after a short pause so a burst of
 * edits is one request. When the server refuses, the recipe goes back to the last
 * version it accepted and `error` says why.
 */
export function createRecipeStore(siteId: string, options: RecipeStoreOptions = {}): RecipeStore {
  const api = options.api ?? httpRecipeApi
  const debounceMs = options.debounceMs ?? SAVE_DEBOUNCE_MS

  const recipe = ref<Recipe>(emptyRecipe())
  const status = ref<string | null>(null)
  const loaded = ref(false)
  const loading = ref(false)
  const saveState = ref<SaveState>('idle')
  const lastSaved = shallowRef<SiteRecipeResponse | null>(null)
  const error = ref<string | null>(null)

  let confirmed: Recipe = emptyRecipe()
  let dirty = false
  let timer: ReturnType<typeof setTimeout> | null = null
  let inFlight: Promise<void> | null = null
  let disposed = false
  let loadAbort: AbortController | null = null

  function clearTimer() {
    if (timer) clearTimeout(timer)
    timer = null
  }

  function schedule() {
    clearTimer()
    timer = setTimeout(() => void flush(), debounceMs)
  }

  async function send(): Promise<void> {
    const sent = recipe.value
    dirty = false
    saveState.value = 'saving'
    try {
      const site = await api.save(siteId, sent)
      if (disposed) return
      confirmed = sent
      status.value = site.status ?? 'stale'
      lastSaved.value = site
      saveState.value = dirty ? 'saving' : 'saved'
    } catch (caught) {
      if (disposed) return
      recipe.value = confirmed
      dirty = false
      clearTimer()
      error.value = `${messageOf(caught, 'The recipe could not be saved.')} The last saved recipe is shown.`
      saveState.value = 'error'
    }
  }

  async function flush(): Promise<boolean> {
    clearTimer()
    // A save already on its way counts too: the edit it carries may be the one asked for.
    let waited = false
    while (inFlight) {
      waited = true
      await inFlight
    }
    if (waited && saveState.value === 'error') return false
    if (!dirty || disposed) return true
    inFlight = send().finally(() => {
      inFlight = null
    })
    await inFlight
    if (saveState.value === 'error') return false
    // Edits made while the request was running.
    if (dirty && !disposed) return flush()
    return true
  }

  async function reload(): Promise<void> {
    loadAbort?.abort()
    const abort = new AbortController()
    loadAbort = abort
    loading.value = true
    try {
      const site = await api.load(siteId, abort.signal)
      if (disposed || abort.signal.aborted) return
      const parsed = parseRecipe(site.recipe ?? null)
      status.value = site.status ?? null
      confirmed = parsed
      // A change made while the page was loading wins over the stored one.
      if (!dirty) recipe.value = parsed
      loaded.value = true
      error.value = null
    } catch (caught) {
      if (disposed || abort.signal.aborted) return
      error.value = messageOf(caught, 'The recipe could not be loaded.')
    } finally {
      if (loadAbort === abort) {
        loading.value = false
        loadAbort = null
      }
    }
  }

  function update(change: (current: Recipe) => Recipe): boolean {
    const next = change(recipe.value)
    const problems = validateRecipe(next)
    if (problems.length > 0) {
      error.value = problems[0]!
      return false
    }
    error.value = null
    recipe.value = next
    dirty = true
    saveState.value = 'saving'
    schedule()
    return true
  }

  void reload()

  return {
    siteId,
    recipe: readonly(recipe) as Readonly<Ref<Recipe>>,
    status: readonly(status),
    loaded: readonly(loaded),
    loading: readonly(loading),
    saveState: readonly(saveState),
    lastSaved: readonly(lastSaved) as Readonly<Ref<SiteRecipeResponse | null>>,
    error: readonly(error),
    update,
    flush,
    reload,
    clearError: () => {
      error.value = null
      if (saveState.value === 'error') saveState.value = 'idle'
    },
    dispose() {
      disposed = true
      clearTimer()
      loadAbort?.abort()
    },
  }
}

// Panels for the same site share one store, so an op added in one shows up in the others.
const stores = new Map<string, { store: RecipeStore; users: number }>()

function acquire(siteId: string): RecipeStore {
  let entry = stores.get(siteId)
  if (!entry) {
    entry = { store: createRecipeStore(siteId), users: 0 }
    stores.set(siteId, entry)
  }
  entry.users += 1
  return entry.store
}

function release(siteId: string): void {
  const entry = stores.get(siteId)
  if (!entry) return
  entry.users -= 1
  if (entry.users > 0) return
  // Save what is pending before the store goes away.
  void entry.store.flush().finally(() => {
    if (stores.get(siteId) === entry && entry.users <= 0) {
      stores.delete(siteId)
      entry.store.dispose()
    }
  })
}

/** Forget every shared store (tests). */
export function resetRecipeStores(): void {
  for (const { store } of stores.values()) store.dispose()
  stores.clear()
}

/** The shared recipe store of a site. Switches stores when `siteId` changes. */
export function useRecipe(siteId: MaybeRefOrGetter<string>) {
  const store = shallowRef<RecipeStore>(acquire(toValue(siteId)))

  watch(
    () => toValue(siteId),
    (next, previous) => {
      if (next === previous) return
      store.value = acquire(next)
      release(previous)
    },
  )
  if (getCurrentScope()) onScopeDispose(() => release(store.value.siteId))

  return {
    store,
    recipe: computed(() => store.value.recipe.value),
    status: computed(() => store.value.status.value),
    loaded: computed(() => store.value.loaded.value),
    loading: computed(() => store.value.loading.value),
    saveState: computed(() => store.value.saveState.value),
    lastSaved: computed(() => store.value.lastSaved.value),
    error: computed(() => store.value.error.value),
    update: (change: (recipe: Recipe) => Recipe) => store.value.update(change),
    flush: () => store.value.flush(),
    reload: () => store.value.reload(),
    clearError: () => store.value.clearError(),
  }
}
