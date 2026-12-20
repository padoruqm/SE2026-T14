import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'

import { ApiError } from '@/shared/http'

import { addOp, removeOp, type ClassFilterOp, type Recipe, type RecipeOp } from '../recipe'
import {
  createRecipeStore,
  httpRecipeApi,
  resetRecipeStores,
  SAVE_DEBOUNCE_MS,
  useRecipe,
  type RecipeApi,
} from '../useRecipe'

const filter: ClassFilterOp = { type: 'classFilter', keep: [2], excludeOverlap: false }
const stored: Recipe = { version: 1, ops: [filter] }

function makeApi(overrides: Partial<RecipeApi> = {}) {
  return {
    load: vi.fn<RecipeApi['load']>(() => Promise.resolve({ status: 'ready', recipe: stored })),
    save: vi.fn<RecipeApi['save']>(() => Promise.resolve({ status: 'stale' })),
    ...overrides,
  }
}

beforeEach(() => vi.useFakeTimers())
afterEach(() => {
  resetRecipeStores()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('createRecipeStore', () => {
  it('loads the recipe of the site', async () => {
    const api = makeApi()
    const store = createRecipeStore('site_1', { api })
    expect(store.loading.value).toBe(true)
    await vi.advanceTimersByTimeAsync(0)

    expect(api.load).toHaveBeenCalledWith('site_1', expect.anything())
    expect(store.recipe.value).toEqual(stored)
    expect(store.status.value).toBe('ready')
    expect(store.loaded.value).toBe(true)
    expect(store.loading.value).toBe(false)
  })

  it('starts empty for a site that was never edited', async () => {
    const api = makeApi({
      load: vi.fn<RecipeApi['load']>(() => Promise.resolve({ status: 'empty', recipe: null })),
    })
    const store = createRecipeStore('site_1', { api })
    await vi.advanceTimersByTimeAsync(0)
    expect(store.recipe.value).toEqual({ version: 1, ops: [] })
  })

  it('reports a load that fails or returns a bad recipe', async () => {
    const failing = createRecipeStore('site_1', {
      api: makeApi({
        load: vi.fn<RecipeApi['load']>(() =>
          Promise.reject(new ApiError(404, 'NOT_FOUND', 'No such site')),
        ),
      }),
    })
    await vi.advanceTimersByTimeAsync(0)
    expect(failing.error.value).toContain('This site no longer exists')
    expect(failing.loaded.value).toBe(false)

    const bad = createRecipeStore('site_2', {
      api: makeApi({
        load: vi.fn<RecipeApi['load']>(() => Promise.resolve({ recipe: { version: 7, ops: [] } })),
      }),
    })
    await vi.advanceTimersByTimeAsync(0)
    expect(bad.error.value).toContain('unsupported version')
  })

  it('shows an edit at once and saves one PATCH after the pause', async () => {
    const api = makeApi()
    const store = createRecipeStore('site_1', { api })
    await vi.advanceTimersByTimeAsync(0)

    const box: RecipeOp = {
      type: 'box',
      center: [0, 0, 0],
      size: [1, 1, 1],
      rotationZ: 0,
      mode: 'inside',
    }
    expect(store.update((recipe) => addOp(recipe, box))).toBe(true)
    expect(store.update((recipe) => removeOp(recipe, 0))).toBe(true)
    expect(store.recipe.value.ops).toEqual([box])
    expect(store.saveState.value).toBe('saving')
    expect(api.save).not.toHaveBeenCalled()

    await vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS)
    expect(api.save).toHaveBeenCalledTimes(1)
    expect(api.save).toHaveBeenCalledWith('site_1', { version: 1, ops: [box] })
    expect(store.saveState.value).toBe('saved')
    expect(store.status.value).toBe('stale')
  })

  it('refuses an invalid recipe without touching the state or the server', async () => {
    const api = makeApi()
    const store = createRecipeStore('site_1', { api })
    await vi.advanceTimersByTimeAsync(0)

    const ok = store.update((recipe) =>
      addOp(recipe, { type: 'classFilter', keep: [], excludeOverlap: false }),
    )
    expect(ok).toBe(false)
    expect(store.error.value).toContain('at least one class')
    expect(store.recipe.value).toEqual(stored)
    await vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS * 2)
    expect(api.save).not.toHaveBeenCalled()
  })

  it('goes back to the last saved recipe when the server refuses', async () => {
    const api = makeApi({
      save: vi.fn<RecipeApi['save']>(() =>
        Promise.reject(new ApiError(409, 'LOCKED', 'Locked', { heldBy: 'alice' })),
      ),
    })
    const store = createRecipeStore('site_1', { api })
    await vi.advanceTimersByTimeAsync(0)

    store.update((recipe) => removeOp(recipe, 0))
    expect(store.recipe.value.ops).toEqual([])
    await vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS)

    expect(store.recipe.value).toEqual(stored)
    expect(store.saveState.value).toBe('error')
    expect(store.error.value).toContain('alice is editing this project')
    store.clearError()
    expect(store.error.value).toBeNull()
    expect(store.saveState.value).toBe('idle')
  })

  it('sends edits made while a save is running afterwards', async () => {
    let finish: () => void = () => {}
    const api = makeApi({
      save: vi
        .fn<RecipeApi['save']>()
        .mockImplementationOnce(
          () => new Promise((resolve) => (finish = () => resolve({ status: 'stale' }))),
        )
        .mockResolvedValue({ status: 'stale' }),
    })
    const store = createRecipeStore('site_1', { api })
    await vi.advanceTimersByTimeAsync(0)

    store.update((recipe) => removeOp(recipe, 0))
    await vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS)
    expect(api.save).toHaveBeenCalledTimes(1)

    store.update((recipe) => addOp(recipe, filter))
    finish()
    await vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS)
    expect(api.save).toHaveBeenCalledTimes(2)
    expect(api.save).toHaveBeenLastCalledWith('site_1', { version: 1, ops: [filter] })
  })

  it('flush sends pending edits without waiting', async () => {
    const api = makeApi()
    const store = createRecipeStore('site_1', { api })
    await vi.advanceTimersByTimeAsync(0)
    store.update((recipe) => removeOp(recipe, 0))
    expect(await store.flush()).toBe(true)
    expect(api.save).toHaveBeenCalledTimes(1)
    expect(await store.flush()).toBe(true)
  })

  it('flush says when the edit it sends could not be saved', async () => {
    const api = makeApi({
      save: vi.fn<RecipeApi['save']>(() =>
        Promise.reject(new ApiError(503, 'UNAVAILABLE', 'Down')),
      ),
    })
    const store = createRecipeStore('site_1', { api })
    await vi.advanceTimersByTimeAsync(0)
    store.update((recipe) => removeOp(recipe, 0))

    expect(await store.flush()).toBe(false)
    expect(store.saveState.value).toBe('error')
    expect(store.recipe.value).toEqual(stored)
  })

  it('flush says when a save already on its way fails', async () => {
    let fail: () => void = () => {}
    const api = makeApi({
      save: vi.fn<RecipeApi['save']>(
        () => new Promise((_resolve, reject) => (fail = () => reject(new Error('Network down')))),
      ),
    })
    const store = createRecipeStore('site_1', { api })
    await vi.advanceTimersByTimeAsync(0)
    store.update((recipe) => removeOp(recipe, 0))
    await vi.advanceTimersByTimeAsync(SAVE_DEBOUNCE_MS)
    expect(api.save).toHaveBeenCalledTimes(1)

    const flushed = store.flush()
    fail()
    expect(await flushed).toBe(false)
    expect(api.save).toHaveBeenCalledTimes(1)
  })

  it('keeps a change made while loading', async () => {
    let resolve: (value: { recipe: Recipe }) => void = () => {}
    const api = makeApi({
      load: vi.fn<RecipeApi['load']>(() => new Promise((r) => (resolve = r as typeof resolve))),
    })
    const store = createRecipeStore('site_1', { api })
    store.update((recipe) => addOp(recipe, filter))
    resolve({ recipe: { version: 1, ops: [] } })
    await vi.advanceTimersByTimeAsync(0)
    expect(store.recipe.value.ops).toEqual([filter])
  })
})

describe('httpRecipeApi', () => {
  it('reads and patches /api/sites/{id}', async () => {
    const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(Response.json({ status: 'stale' })))
    vi.stubGlobal('fetch', fetchMock)
    await httpRecipeApi.load('site 1')
    await httpRecipeApi.save('site_1', stored)

    expect(fetchMock.mock.calls[0]![0]).toBe('/api/sites/site%201')
    expect(fetchMock.mock.calls[1]![0]).toBe('/api/sites/site_1')
    const init = fetchMock.mock.calls[1]![1]!
    expect(init.method).toBe('PATCH')
    expect(JSON.parse(init.body as string)).toEqual({ recipe: stored })
  })
})

describe('useRecipe', () => {
  it('shares one store between panels of the same site and saves when the last one goes', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>((_url, init) =>
        Promise.resolve(
          Response.json(
            init?.method === 'PATCH' ? { status: 'stale' } : { status: 'ready', recipe: stored },
          ),
        ),
      ),
    )
    const one = effectScope()
    const two = effectScope()
    const a = one.run(() => useRecipe('site_1'))!
    const b = two.run(() => useRecipe('site_1'))!
    await vi.advanceTimersByTimeAsync(0)

    expect(a.store.value).toBe(b.store.value)
    a.update((recipe) => removeOp(recipe, 0))
    expect(b.recipe.value.ops).toEqual([])

    one.stop()
    two.stop()
    await vi.advanceTimersByTimeAsync(0)
    expect(vi.mocked(fetch).mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(true)
  })

  it('switches to the store of another site', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>((url) =>
        Promise.resolve(
          Response.json({
            recipe: String(url).endsWith('site_2') ? { version: 1, ops: [] } : stored,
          }),
        ),
      ),
    )
    const siteId = ref('site_1')
    const scope = effectScope()
    const tools = scope.run(() => useRecipe(siteId))!
    await vi.advanceTimersByTimeAsync(0)
    expect(tools.recipe.value.ops).toHaveLength(1)

    siteId.value = 'site_2'
    await nextTick()
    await vi.advanceTimersByTimeAsync(0)
    expect(tools.store.value.siteId).toBe('site_2')
    expect(tools.recipe.value.ops).toHaveLength(0)
    scope.stop()
  })
})
