import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { effectScope, ref } from 'vue'

import { resetAuth, useAuth } from '@/features/auth/useAuth'
import CutPanel from '@/features/editor-tools/CutPanel.vue'
import FilterPanel from '@/features/editor-tools/FilterPanel.vue'
import PolygonPanel from '@/features/editor-tools/PolygonPanel.vue'
import RecipePanel from '@/features/editor-tools/RecipePanel.vue'
import { resetRecipeStores, useRecipe } from '@/features/editor-tools/useRecipe'
import { editingProject } from '@/features/projects/editing'
import { mountPotreeViewer, type PotreeViewerHandle } from '@/features/viewer/potreeViewer'
import { resetSceneBackground } from '@/features/viewer/sceneBackground'

import EditorPage from '../EditorPage.vue'
import { useSiteViews } from '../siteViews'
import type { Site } from '../api'
import { fakePicking } from '@/features/viewer/__tests__/fakePicking'

vi.mock('@/features/viewer/checkWebGL', () => ({ checkWebGL: vi.fn<() => boolean>(() => true) }))
vi.mock('@/features/viewer/potreeViewer', () => ({
  mountPotreeViewer: vi.fn<typeof mountPotreeViewer>(),
}))
vi.mock('@/features/projects/useProjectLock', () => ({
  useProjectLock: () => ({
    state: ref('held'),
    heldBy: ref(null),
    error: ref(null),
    acquire: vi.fn<() => void>(),
  }),
}))

const fetchMock = vi.fn<typeof fetch>()

function site(id: string, status: Site['status'], dataset: string | null): Site {
  return {
    id,
    projectId: 'prj_1',
    name: `Site ${id}`,
    status,
    error: null,
    recipe: { version: 1, ops: [] },
    datasetId: dataset,
    viewerUrl: dataset ? `/api/pointcloud/${dataset}/viewer/metadata.json` : null,
    pointCount: null,
    bounds: null,
    layerId: 'layer_1',
    crs: 'EPSG:28356',
    polygon: [],
    polygonCrs: [],
    tileIds: [],
    createdBy: 'erin',
    createdAt: '2026-12-02T09:00:00Z',
    updatedAt: '2026-12-02T09:00:00Z',
  }
}

function handle() {
  return {
    dispose: vi.fn<() => void>(),
    resetView: vi.fn<() => void>(),
    setPointSize: vi.fn<() => void>(),
    setColorMode: vi.fn<() => void>(),
    setBackground: vi.fn<() => void>(),
    setClassVisibility: vi.fn<() => void>(),
    levelCamera: vi.fn<() => void>(),
    setPivotAtCenter: vi.fn<() => void>(),
    getCameraTilt: () => 0,
    applySettings: vi.fn<() => void>(),
    getSettings: vi.fn<() => { moveSpeed: number }>(() => ({ moveSpeed: 5 })),
    supportsEdl: () => true,
    getElevationBounds: () => [0, 10],
    getCamera: () => ({ position: { x: 1, y: 2, z: 3 }, target: { x: 4, y: 5, z: 6 } }),
    setPreset: vi.fn<() => void>(),
    getStats: () => ({ visiblePoints: 0, pointBudget: 1000000 }),
    onSettingsChange: () => () => {},
    onUpdate: () => () => {},
    enableMeasure: () => () => {},
    picking: fakePicking().picking,
    project: () => ({ x: 0, y: 0, visible: false }),
    raw: {},
  } as unknown as PotreeViewerHandle
}

let sites: Site[]
let estimate: Record<string, unknown> = { level: 'ok' }
let buildPolls = 0
let patches: unknown[] = []
let patchFails = false

function api(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const url = new URL(input instanceof Request ? input.url : String(input), 'http://localhost')
  const path = url.pathname
  if (path === '/api/projects/prj_1/sites') return Promise.resolve(Response.json(sites))
  if (path.endsWith('/estimate')) return Promise.resolve(Response.json(estimate))
  if (path === '/api/projects/prj_1')
    return Promise.resolve(Response.json({ id: 'prj_1', name: 'P', crs: null }))
  if (path === '/api/sites/site_c/build' && init?.method === 'POST') {
    sites = sites.map((item) => (item.id === 'site_c' ? { ...item, status: 'building' } : item))
    return Promise.resolve(
      Response.json(
        {
          id: 'job_1',
          type: 'site-build',
          state: 'queued',
          progress: 0,
          resultId: null,
          error: null,
        },
        { status: 202 },
      ),
    )
  }
  if (path === '/api/job/job_1') {
    buildPolls += 1
    sites = sites.map((item) => (item.id === 'site_c' ? site('site_c', 'ready', 'pc_c') : item))
    return Promise.resolve(
      Response.json({
        id: 'job_1',
        type: 'site-build',
        state: 'succeeded',
        progress: 100,
        resultId: 'pc_c',
        error: null,
      }),
    )
  }
  const siteMatch = /^\/api\/sites\/([^/]+)$/.exec(path)
  if (siteMatch && init?.method === 'PATCH' && patchFails) {
    return Promise.resolve(
      Response.json(
        { error: { code: 'INTERNAL_ERROR', message: 'Server error', requestId: 'r', details: {} } },
        { status: 500 },
      ),
    )
  }
  if (siteMatch && init?.method === 'PATCH') {
    const body = JSON.parse(String(init.body)) as { recipe: Site['recipe'] }
    sites = sites.map((item) =>
      item.id === siteMatch[1]
        ? { ...item, recipe: body.recipe, status: item.datasetId ? 'stale' : 'empty' }
        : item,
    )
    patches.push(body)
    return Promise.resolve(Response.json(sites.find((s) => s.id === siteMatch[1])))
  }
  if (siteMatch) return Promise.resolve(Response.json(sites.find((s) => s.id === siteMatch[1])))
  return Promise.resolve(Response.json({ error: { code: 'NOT_FOUND' } }, { status: 404 }))
}

/** An editor has pressed Edit (the lock itself is mocked as held) unless `editing` is false. */
async function mountPage(siteId: string, role: 'editor' | 'viewer' = 'editor', editing = true) {
  useAuth().user.value = { id: 'u', username: 'erin', role, impersonator: null }
  editingProject.value = role === 'editor' && editing ? 'prj_1' : null
  const wrapper = mount(EditorPage, {
    props: { id: 'prj_1', siteId },
    global: {
      stubs: {
        RouterLink: { props: ['to'], template: '<a :href="to"><slot /></a>' },
        MetadataPanel: true,
      },
    },
  })
  mounted.push(wrapper)
  await flushPromises()
  return wrapper
}

// Pages left mounted would all answer the hotkeys of the next test.
const mounted: { unmount(): void }[] = []

beforeEach(() => {
  resetAuth()
  resetRecipeStores()
  useSiteViews().clear()
  buildPolls = 0
  patches = []
  patchFails = false
  sites = [
    site('site_a', 'ready', 'pc_a'),
    site('site_b', 'stale', 'pc_b'),
    site('site_c', 'empty', null),
  ]
  fetchMock.mockReset()
  fetchMock.mockImplementation(api)
  vi.stubGlobal('fetch', fetchMock)
  vi.mocked(mountPotreeViewer).mockReset()
  vi.mocked(mountPotreeViewer).mockImplementation(() => Promise.resolve(handle()))
})

afterEach(() => {
  mounted.splice(0).forEach((wrapper) => wrapper.unmount())
  vi.unstubAllGlobals()
})

describe('EditorPage', () => {
  it('lists every site of the project with its status and marks the open one', async () => {
    const wrapper = await mountPage('site_a')
    const links = wrapper.findAll('a.site-link')

    expect(links.map((link) => link.text().replace(/\s+/g, ''))).toEqual([
      'Sitesite_aready',
      'Sitesite_bstale',
      'Sitesite_cempty',
    ])
    expect(links[0]!.attributes('aria-current')).toBe('page')
    expect(links[0]!.attributes('href')).toBe('/projects/prj_1/sites/site_a')
  })

  it('keeps the tools off with a reason until the editor presses Edit', async () => {
    const wrapper = await mountPage('site_b', 'editor', false)

    expect(wrapper.get('[data-testid="edit-project"]').text()).toBe('Edit')
    const rebuild = wrapper.findAll('.aside-actions button').find((b) => b.text() === 'Rebuild')!
    expect(rebuild.attributes('disabled')).toBeDefined()
    expect(rebuild.attributes('title')).toBe('Press Edit to change this site')
    expect(wrapper.find('.stale-banner button').exists()).toBe(false)
  })

  it('keeps a viewer only for the active tab', async () => {
    const wrapper = await mountPage('site_a')
    expect(mountPotreeViewer).toHaveBeenCalledOnce()
    expect(vi.mocked(mountPotreeViewer).mock.calls[0]![1]).toContain(
      '/api/pointcloud/pc_a/viewer/metadata.json',
    )
    const first = await vi.mocked(mountPotreeViewer).mock.results[0]!.value

    await wrapper.setProps({ siteId: 'site_b' })
    await flushPromises()

    expect(first.dispose).toHaveBeenCalledOnce()
    expect(mountPotreeViewer).toHaveBeenCalledTimes(2)
    expect(vi.mocked(mountPotreeViewer).mock.calls[1]![1]).toContain('pc_b')
  })

  it('restores the camera and settings of a site when its tab comes back', async () => {
    const wrapper = await mountPage('site_a')
    useSiteViews().update('site_a', { pointSize: 4 })

    await wrapper.setProps({ siteId: 'site_b' })
    await flushPromises()
    await wrapper.setProps({ siteId: 'site_a' })
    await flushPromises()

    const options = vi.mocked(mountPotreeViewer).mock.calls[2]![4]!
    expect(options.camera).toEqual({ position: { x: 1, y: 2, z: 3 }, target: { x: 4, y: 5, z: 6 } })
    expect(useSiteViews().get('site_a').pointSize).toBe(4)
  })

  it('shows the stale banner with a Rebuild button', async () => {
    const wrapper = await mountPage('site_b')

    expect(wrapper.get('.stale-banner').text()).toContain('Recipe changed:')
    expect(wrapper.get('.stale-banner button').text()).toBe('Rebuild')
    expect((await mountPage('site_a')).find('.stale-banner').exists()).toBe(false)
  })

  it('shows the stale banner from the answer to a recipe save', async () => {
    const wrapper = await mountPage('site_a')
    expect(wrapper.find('.stale-banner').exists()).toBe(false)

    const scope = effectScope()
    const recipe = scope.run(() => useRecipe('site_a'))!
    await vi.waitFor(() => expect(recipe.loaded.value).toBe(true))
    recipe.update(() => ({
      version: 1,
      ops: [{ type: 'classFilter', keep: [2, 9], excludeOverlap: true }],
    }))

    await vi.waitFor(() => expect(patches).toHaveLength(1), { timeout: 2000 })
    await flushPromises()
    expect(patches[0]).toEqual({
      recipe: { version: 1, ops: [{ type: 'classFilter', keep: [2, 9], excludeOverlap: true }] },
    })
    expect(wrapper.get('.stale-banner').text()).toContain('Rebuild to apply it')
    scope.stop()
  })

  it('does not start a build when the pending recipe edit cannot be saved', async () => {
    patchFails = true
    const wrapper = await mountPage('site_c')
    const scope = effectScope()
    const recipe = scope.run(() => useRecipe('site_c'))!
    await vi.waitFor(() => expect(recipe.loaded.value).toBe(true))
    recipe.update(() => ({
      version: 1,
      ops: [{ type: 'classFilter', keep: [2], excludeOverlap: false }],
    }))

    // Build right away: the edit is still waiting for its save.
    await wrapper.get('[data-state="empty"] button').trigger('click')
    await flushPromises()

    const calls = fetchMock.mock.calls.map(
      ([input, init]) => `${init?.method ?? 'GET'} ${String(input)}`,
    )
    expect(
      calls.some((call) => call.startsWith('PATCH') && call.endsWith('/api/sites/site_c')),
    ).toBe(true)
    expect(calls.some((call) => call.endsWith('/api/sites/site_c/build'))).toBe(false)
    expect(wrapper.get('[data-testid="build-blocked"]').text()).toContain('Build not started')
    expect(wrapper.find('[data-state="building"]').exists()).toBe(false)

    // Once the server takes the edit, Build goes ahead.
    patchFails = false
    recipe.update(() => ({
      version: 1,
      ops: [{ type: 'classFilter', keep: [2], excludeOverlap: false }],
    }))
    await wrapper.get('[data-state="empty"] button').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-testid="build-blocked"]').exists()).toBe(false)
    expect(
      fetchMock.mock.calls.some(([input]) => String(input).endsWith('/api/sites/site_c/build')),
    ).toBe(true)
    scope.stop()
  })

  it('hides Build and Rebuild from a viewer', async () => {
    const wrapper = await mountPage('site_b', 'viewer')

    expect(wrapper.find('.stale-banner button').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('Rebuild')
    expect(wrapper.get('[data-testid="readonly-badge"]').text()).toContain('Viewer')
  })

  it('shows an empty state with Build for a site without data, then builds it', async () => {
    const wrapper = await mountPage('site_c')
    expect(mountPotreeViewer).not.toHaveBeenCalled()
    expect(wrapper.get('[data-state="empty"]').text()).toContain('No 3D data yet')

    await wrapper.get('[data-state="empty"] button').trigger('click')
    expect(
      fetchMock.mock.calls.some(
        ([input, init]) =>
          String(input).endsWith('/api/sites/site_c/build') && init?.method === 'POST',
      ),
    ).toBe(true)
    expect(wrapper.find('[data-state="building"]').exists()).toBe(true)

    await vi.waitFor(() => expect(mountPotreeViewer).toHaveBeenCalledOnce(), { timeout: 4000 })
    expect(buildPolls).toBeGreaterThan(0)
    expect(vi.mocked(mountPotreeViewer).mock.calls[0]![1]).toContain('pc_c')
  })
})

describe('EditorPage 3D view look', () => {
  async function press(key: string) {
    window.dispatchEvent(new KeyboardEvent('keydown', { key, code: `Key${key.toUpperCase()}` }))
    await flushPromises()
    window.dispatchEvent(new KeyboardEvent('keyup', { key, code: `Key${key.toUpperCase()}` }))
    await flushPromises()
  }

  beforeEach(() => {
    localStorage.clear()
    resetSceneBackground()
  })

  it('steps the background with B and the toolbar button, and tells the overlays', async () => {
    const wrapper = await mountPage('site_a')
    const ready = (await vi.mocked(mountPotreeViewer).mock.results[0]!.value) as PotreeViewerHandle
    const stage = () => wrapper.get('.editor-stage')
    expect(stage().classes()).toContain('scene-dark')

    await press('b')
    expect(ready.setBackground).toHaveBeenLastCalledWith('light-gradient')
    await wrapper.get('[data-testid="background-toggle"]').trigger('click')
    expect(ready.setBackground).toHaveBeenLastCalledWith('black')
    expect(stage().classes()).toContain('scene-dark')
    await press('b')
    expect(ready.setBackground).toHaveBeenLastCalledWith('grey')
    expect(stage().classes()).toContain('scene-light')
    expect(stage().attributes('style')).toContain('--scene-fg: #11161c')
    expect(localStorage.getItem('pce.sceneBackground')).toBe('grey')
  })

  it('steps the point budget with - and = and says what a hotkey did', async () => {
    const wrapper = await mountPage('site_a')
    const ready = (await vi.mocked(mountPotreeViewer).mock.results[0]!.value) as PotreeViewerHandle

    window.dispatchEvent(new KeyboardEvent('keydown', { key: '=' }))
    await flushPromises()
    window.dispatchEvent(new KeyboardEvent('keyup', { key: '=' }))
    await flushPromises()
    expect(useSiteViews().get('site_a').settings.pointBudget).toBe(2_000_000)
    expect(ready.applySettings).toHaveBeenLastCalledWith(
      expect.objectContaining({ pointBudget: 2_000_000 }),
    )
    expect(wrapper.find('[data-testid="hotkey-feedback"]').text()).toContain(
      'Point budget: High (2M points)',
    )

    // Minus steps back down (the key library reads a bare '-' as a separator).
    window.dispatchEvent(new KeyboardEvent('keydown', { key: '-', code: 'Minus' }))
    await flushPromises()
    window.dispatchEvent(new KeyboardEvent('keyup', { key: '-', code: 'Minus' }))
    await flushPromises()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: '-', code: 'Minus' }))
    await flushPromises()
    window.dispatchEvent(new KeyboardEvent('keyup', { key: '-', code: 'Minus' }))
    await flushPromises()
    expect(useSiteViews().get('site_a').settings.pointBudget).toBe(500_000)

    await press('o')
    expect(wrapper.find('[data-testid="hotkey-feedback"]').text()).toContain('Orthographic')
  })

  it('cycles the elevation colours with G and switches to Elevation', async () => {
    const wrapper = await mountPage('site_a')
    const ready = (await vi.mocked(mountPotreeViewer).mock.results[0]!.value) as PotreeViewerHandle
    useSiteViews().update('site_a', { colorMode: 'rgb' })

    await press('g')
    expect(useSiteViews().get('site_a').settings.colorRamp).toBe('viridis')
    expect(useSiteViews().get('site_a').colorMode).toBe('elevation')
    expect(ready.applySettings).toHaveBeenLastCalledWith(
      expect.objectContaining({ colorRamp: 'viridis' }),
    )
    expect(wrapper.get('[data-testid="hotkey-feedback"]').text()).toBe('Elevation colours: Viridis')
  })

  it('switches between perspective and orthographic with O', async () => {
    await mountPage('site_a')
    const ready = (await vi.mocked(mountPotreeViewer).mock.results[0]!.value) as PotreeViewerHandle

    await press('o')
    expect(useSiteViews().get('site_a').settings.projection).toBe('orthographic')
    expect(ready.applySettings).toHaveBeenLastCalledWith(
      expect.objectContaining({ projection: 'orthographic' }),
    )
    await press('o')
    expect(useSiteViews().get('site_a').settings.projection).toBe('perspective')
  })

  it('hides classes per site, shows the legend in classification colours and a chip otherwise', async () => {
    const wrapper = await mountPage('site_a')
    const ready = (await vi.mocked(mountPotreeViewer).mock.results[0]!.value) as PotreeViewerHandle
    useSiteViews().update('site_a', { classes: { hidden: [9], hideOthers: false } })
    await flushPromises()

    expect(ready.setClassVisibility).toHaveBeenLastCalledWith({ hidden: [9], hideOthers: false })
    expect(wrapper.get('.classes-chip').text()).toContain('1 class hidden')
    useSiteViews().update('site_a', { colorMode: 'classification' })
    await flushPromises()
    expect(wrapper.find('.classes-chip').exists()).toBe(false)
    expect(wrapper.find('.classification-legend').exists()).toBe(true)
    expect(useSiteViews().get('site_b').classes).toEqual({ hidden: [], hideOthers: false })
  })
})

describe('EditorPage against the real site shapes', () => {
  it('explains an interrupted build and keeps the previous 3D view', async () => {
    sites[0] = { ...site('site_a', 'failed', 'pc_a'), error: 'interrupted' }
    const wrapper = await mountPage('site_a')

    const banner = wrapper.get('[data-testid="failed-banner"]')
    expect(banner.text()).toContain('The server restarted while this site was building')
    expect(banner.get('button').text()).toBe('Rebuild')
    expect(mountPotreeViewer).toHaveBeenCalledOnce()
  })

  it('shows the build error with Rebuild when a failed site has no data', async () => {
    sites[2] = {
      ...site('site_c', 'failed', null),
      error: 'The site and its recipe keep no points',
    }
    const wrapper = await mountPage('site_c')

    const message = wrapper.get('[data-state="failed"]')
    expect(message.text()).toContain('keep no points')
    expect(message.get('button').text()).toBe('Rebuild')
  })

  it('warns about a large site and turns Build off above the limit', async () => {
    estimate = {
      points: 60_000_000,
      tiles: 12,
      areaM2: 4e6,
      level: 'warn',
      warnPoints: 50e6,
      maxPoints: 150e6,
    }
    const warned = await mountPage('site_c')
    expect(warned.get('[data-testid="size-note"]').text()).toContain('Large site: about 60')
    expect(warned.get('[data-state="empty"] button').attributes('disabled')).toBeUndefined()

    estimate = { ...estimate, points: 200_000_000, level: 'over' }
    const refused = await mountPage('site_c')
    expect(refused.get('[data-testid="size-note"]').text()).toContain('Too large to build')
    expect(refused.get('[data-state="empty"] button').attributes('disabled')).toBeDefined()
    estimate = { level: 'ok' }
  })

  it('says why a build is refused instead of waiting forever', async () => {
    fetchMock.mockImplementation((input, init) => {
      if (String(input).endsWith('/api/sites/site_c/build')) {
        return Promise.resolve(
          Response.json(
            {
              error: {
                code: 'CONFLICT',
                message: 'The site does not overlap any tile of its survey layer',
              },
            },
            { status: 409 },
          ),
        )
      }
      return api(input, init)
    })
    const wrapper = await mountPage('site_c')

    await wrapper.get('[data-state="empty"] button').trigger('click')
    await flushPromises()

    expect(wrapper.get('[data-state="failed"]').text()).toContain('No tile of this site’s survey')
  })
})

describe('editor tool panels', () => {
  const panels = { CutPanel, FilterPanel, PolygonPanel, RecipePanel }

  it.each(Object.entries(panels))(
    '%s takes siteId, projectId, viewer and readonly and can emit recipe-changed',
    (_name, panel) => {
      // FilterPanel also takes the optional `fromView` (the classes Show classes shows).
      expect(
        Object.keys(panel.props as object)
          .filter((name) => name !== 'fromView')
          .sort(),
      ).toEqual(['projectId', 'readonly', 'siteId', 'viewer'])
      expect(panel.emits).toContain('recipe-changed')
    },
  )
})
