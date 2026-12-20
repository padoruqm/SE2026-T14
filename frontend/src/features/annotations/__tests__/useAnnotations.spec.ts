import { describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { effectScope, ref } from 'vue'

import { ApiError } from '@/shared/http'

import type { AnnotationApi } from '../api'
import { useAnnotations } from '../useAnnotations'
import { annotation } from './fixtures'

function makeApi(): AnnotationApi {
  return {
    list: vi.fn<AnnotationApi['list']>().mockResolvedValue([annotation()]),
    create: vi
      .fn<AnnotationApi['create']>()
      .mockResolvedValue(annotation({ id: 'ann_2', title: 'New' })),
    update: vi.fn<AnnotationApi['update']>().mockResolvedValue(annotation({ title: 'Renamed' })),
    remove: vi.fn<AnnotationApi['remove']>().mockResolvedValue(undefined),
  }
}

async function setup(api = makeApi(), projectId = ref('prj_1')) {
  const scope = effectScope()
  const store = scope.run(() => useAnnotations(projectId, api))!
  await flushPromises()
  return { store, api, scope, projectId }
}

describe('useAnnotations', () => {
  it('loads the annotations of the project', async () => {
    const { store, api } = await setup()
    expect(api.list).toHaveBeenCalledWith('prj_1', expect.any(AbortSignal))
    expect(store.loaded.value).toBe(true)
    expect(store.items.value.map((item) => item.id)).toEqual(['ann_1'])
  })

  it('adds a created annotation and selects it', async () => {
    const { store, api } = await setup()
    await store.create({ title: 'New', lon: 150.86, lat: -34.67 })
    expect(api.create).toHaveBeenCalledWith('prj_1', { title: 'New', lon: 150.86, lat: -34.67 })
    expect(store.items.value.map((item) => item.id)).toEqual(['ann_1', 'ann_2'])
    expect(store.selected.value?.title).toBe('New')
  })

  it('replaces an edited annotation and drops a deleted one with its selection', async () => {
    const { store } = await setup()
    store.select('ann_1')
    await store.update('ann_1', { title: 'Renamed' })
    expect(store.selected.value?.title).toBe('Renamed')

    await store.remove('ann_1')
    expect(store.items.value).toEqual([])
    expect(store.selectedId.value).toBeNull()
  })

  it('keeps the list when a write fails', async () => {
    const api = makeApi()
    vi.mocked(api.remove).mockRejectedValue(new ApiError(409, 'LOCKED', 'locked'))
    const { store } = await setup(api)
    await expect(store.remove('ann_1')).rejects.toThrow('locked')
    expect(store.items.value).toHaveLength(1)
  })

  it('describes a failed load in plain words', async () => {
    const api = makeApi()
    vi.mocked(api.list).mockRejectedValue(new ApiError(0, 'NETWORK_ERROR', 'x'))
    const { store } = await setup(api)
    expect(store.error.value).toMatch(/Could not reach the server/)
    expect(store.loaded.value).toBe(false)
  })

  it('asks the map to fly only when a list asks for it', async () => {
    const { store } = await setup()
    store.select('ann_1')
    expect(store.focusRequest.value).toBe(0)
    store.select('ann_1', { focus: true })
    expect(store.focusRequest.value).toBe(1)
  })

  it('opens the dialogs for an existing annotation only', async () => {
    const { store } = await setup()
    store.startEdit('nope')
    expect(store.editor.value).toBeNull()
    store.startEdit('ann_1')
    expect(store.editor.value).toMatchObject({ mode: 'edit' })
    store.askDelete('ann_1')
    expect(store.deleteTarget.value?.id).toBe('ann_1')
    store.closeDialogs()
    expect(store.editor.value).toBeNull()
    expect(store.deleteTarget.value).toBeNull()
  })

  it('reloads and clears the selection when the project changes', async () => {
    const { store, api, projectId } = await setup()
    store.select('ann_1')
    projectId.value = 'prj_2'
    await flushPromises()
    expect(api.list).toHaveBeenLastCalledWith('prj_2', expect.any(AbortSignal))
    expect(store.selectedId.value).toBeNull()
  })
})
