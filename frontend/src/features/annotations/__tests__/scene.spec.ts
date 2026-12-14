import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { effectScope, nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'

import type { Vec3 } from '@/features/measure'
import { fakePicking } from '@/features/viewer/__tests__/fakePicking'
import type { PotreeViewerHandle } from '@/features/viewer/potreeViewer'
import { ApiError } from '@/shared/http'

import type { AnnotationApi } from '../api'
import SceneAnnotationPanel from '../SceneAnnotationPanel.vue'
import SceneAnnotations from '../SceneAnnotations.vue'
import {
  goToDistance,
  pickedAnnotationInput,
  placeAnnotations,
  pointInRing,
  sameCrs,
  type SceneSite,
} from '../scene'
import { useAnnotations } from '../useAnnotations'
import { useSceneAnnotate } from '../useSceneAnnotate'
import { annotation } from './fixtures'

// Kiama Harbour as the backend returns it (EPSG:28356).
const SITE: SceneSite = {
  id: 'site_1',
  crs: 'EPSG:28356',
  polygonCrs: [
    [303650, 6160900],
    [304350, 6160900],
    [304350, 6161500],
    [303650, 6161500],
    [303650, 6160900],
  ],
  bounds: {
    minX: 303637.78,
    minY: 6160903.17,
    minZ: -3.15,
    maxX: 304361.76,
    maxY: 6161504.89,
    maxZ: 49.99,
  },
}

const inside = annotation({ id: 'ann_in', x: 304000.5, y: 6161200.25, z: 12.4, siteId: 'site_1' })
const noHeight = annotation({ id: 'ann_flat', x: 303900, y: 6161000, z: null })
const outside = annotation({ id: 'ann_out', x: 304303.98, y: 6161598.66 })
const otherCrs = annotation({ id: 'ann_7856', x: 304000, y: 6161200, crs: 'EPSG:7856' })

describe('scene helpers', () => {
  it('compares CRS codes without case or spaces', () => {
    expect(sameCrs('epsg:28356 ', 'EPSG:28356')).toBe(true)
    expect(sameCrs('EPSG:28356', 'EPSG:7856')).toBe(false)
    expect(sameCrs('', 'EPSG:28356')).toBe(false)
  })

  it('tests points against the site ring', () => {
    expect(pointInRing(304000, 6161200, SITE.polygonCrs)).toBe(true)
    expect(pointInRing(304400, 6161200, SITE.polygonCrs)).toBe(false)
  })

  it('places the annotations of the site in its CRS and counts the others', () => {
    const { placed, outside: count } = placeAnnotations([inside, noHeight, outside, otherCrs], SITE)
    expect(placed.map((p) => p.annotation.id)).toEqual(['ann_in', 'ann_flat'])
    expect(placed[0]).toMatchObject({
      point: { x: 304000.5, y: 6161200.25, z: 12.4 },
      heightKnown: true,
    })
    // No z: the middle of the site's height range, flagged.
    expect(placed[1]!.point.z).toBeCloseTo((-3.15 + 49.99) / 2)
    expect(placed[1]!.heightKnown).toBe(false)
    expect(count).toBe(2)
  })

  it('skips annotations without z before the site has bounds', () => {
    const { placed } = placeAnnotations([inside, noHeight], { ...SITE, bounds: null })
    expect(placed.map((p) => p.annotation.id)).toEqual(['ann_in'])
  })

  it('builds the POST body of a picked point, rounded to the millimetre', () => {
    const body = pickedAnnotationInput(
      { x: 304000.123456, y: 6161200.98765, z: 12.3456, crs: 'EPSG:28356', siteId: 'site_1' },
      { title: 'Wall', note: null, attributes: { material: 'concrete' } },
    )
    expect(body).toEqual({
      title: 'Wall',
      x: 304000.123,
      y: 6161200.988,
      z: 12.346,
      crs: 'EPSG:28356',
      siteId: 'site_1',
      attributes: { material: 'concrete' },
    })
  })

  it('goes to an annotation from about a tenth of the site away', () => {
    expect(goToDistance(SITE)).toBeCloseTo(Math.hypot(723.98, 601.72) * 0.12)
    expect(goToDistance({ ...SITE, bounds: null })).toBe(80)
  })
})

function makeApi(): AnnotationApi {
  return {
    list: vi.fn<AnnotationApi['list']>().mockResolvedValue([outside]),
    create: vi.fn<AnnotationApi['create']>().mockImplementation(async (_project, input) =>
      annotation({
        id: 'ann_new',
        title: input.title,
        x: input.x!,
        y: input.y!,
        z: input.z ?? null,
        siteId: 'site_1',
      }),
    ),
    update: vi.fn<AnnotationApi['update']>(),
    remove: vi.fn<AnnotationApi['remove']>(),
  }
}

describe('useSceneAnnotate', () => {
  it('takes one pick only while armed, then sends it with the site CRS', async () => {
    const api = makeApi()
    const store = effectScope().run(() => useAnnotations('prj_1', api))!
    const annotate = useSceneAnnotate(store)

    expect(annotate.pick({ x: 1, y: 2, z: 3 }, SITE)).toBe(false)
    annotate.start()
    expect(annotate.pick({ x: 304000.5, y: 6161200.25, z: 12.4 }, SITE)).toBe(true)
    expect(annotate.adding.value).toBe(false)
    expect(annotate.pending.value).toEqual({
      x: 304000.5,
      y: 6161200.25,
      z: 12.4,
      crs: 'EPSG:28356',
      siteId: 'site_1',
    })

    const created = await annotate.submit({ title: 'Wall', note: 'n', attributes: null })
    expect(api.create).toHaveBeenCalledWith('prj_1', {
      title: 'Wall',
      note: 'n',
      x: 304000.5,
      y: 6161200.25,
      z: 12.4,
      crs: 'EPSG:28356',
      siteId: 'site_1',
    })
    expect(created?.id).toBe('ann_new')
    expect(annotate.pending.value).toBeNull()
  })

  it('keeps the picked point and says why when the server refuses', async () => {
    const api = makeApi()
    vi.mocked(api.create).mockRejectedValue(
      new ApiError(409, 'LOCKED', 'Locked', { heldBy: 'other' }),
    )
    const store = effectScope().run(() => useAnnotations('prj_1', api))!
    const annotate = useSceneAnnotate(store)
    annotate.start()
    annotate.pick({ x: 304000, y: 6161200, z: 1 }, SITE)

    expect(await annotate.submit({ title: 'Wall', note: null, attributes: null })).toBeNull()
    expect(annotate.pending.value).not.toBeNull()
    expect(annotate.error.value).toMatch(/other/)
  })
})

/** A Potree handle that projects x, y to pixels around a centre and picks through a real service. */
function fakeHandle() {
  const fake = fakePicking()
  const handle = {
    picking: fake.picking,
    onUpdate: vi.fn<(listener: () => void) => () => void>(() => () => {}),
    project: (point: Vec3) => ({ x: point.x - 303600, y: 6161600 - point.y, visible: true }),
    flyTo: vi.fn<(point: Vec3, distance: number) => void>(),
  }
  return {
    handle: handle as unknown as PotreeViewerHandle,
    mock: handle,
    pick: (point: Vec3) => {
      fake.next.hit = point
      fake.click()
    },
    picking: () => fake.picking.owner === 'annotate',
  }
}

function router() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:rest(.*)*', component: { template: '<div />' } }],
  })
}

afterEach(() => {
  document.body.innerHTML = ''
})

async function mountScene(readonly = false) {
  const api = makeApi()
  vi.mocked(api.list).mockResolvedValue([inside, outside])
  const scope = effectScope()
  const store = scope.run(() => useAnnotations('prj_1', api))!
  const annotate = useSceneAnnotate(store)
  const fake = fakeHandle()
  const placements = () => placeAnnotations(store.items.value, SITE).placed
  const wrapper = mount(
    {
      components: { SceneAnnotations, SceneAnnotationPanel },
      setup: () => ({ store, annotate, fake, placements, SITE, readonly }),
      template: `
        <div>
          <SceneAnnotations :store="store" :annotate="annotate" :handle="fake.handle" :site="SITE"
            :placements="placements()" :readonly="readonly" :site-names="{ site_1: 'Kiama Harbour' }" />
          <SceneAnnotationPanel :store="store" :annotate="annotate" project-id="prj_1"
            :placements="placements()" :outside="1" :readonly="readonly" :can-pick="!readonly" />
        </div>`,
    },
    { attachTo: document.body, global: { plugins: [router()] } },
  )
  await flushPromises()
  return { wrapper, api, store, annotate, fake }
}

describe('picking an annotation in 3D', () => {
  it('goes from Add in 3D to a pin on the cloud', async () => {
    const { wrapper, api, fake } = await mountScene()
    expect(wrapper.findAll('.scene-marker')).toHaveLength(1)
    // Every annotation of the list is in this site: no site chip.
    expect(wrapper.find('.ann-list .site').exists()).toBe(false)
    expect(wrapper.get('[data-testid="annotations-outside"]').text()).toContain('1 more annotation')

    await wrapper.get('[data-testid="annotate-3d"]').trigger('click')
    expect(fake.picking()).toBe(true)
    expect(wrapper.get('[data-testid="scene-annotate-hint"]').text()).toContain('Click a point')

    fake.pick({ x: 304100.4567, y: 6161050.1234, z: 3.21 })
    await nextTick()
    expect(fake.picking()).toBe(false)
    const dialog = document.body.querySelector('[role="dialog"]')!
    expect(dialog.textContent).toContain('E 304100.46  N 6161050.12  z 3.21 m')
    expect(dialog.textContent).toContain('EPSG:28356')

    const title = dialog.querySelector<HTMLInputElement>('input[type="text"]')!
    title.value = 'Boat ramp'
    title.dispatchEvent(new Event('input'))
    dialog.querySelector('form')!.dispatchEvent(new Event('submit'))
    await flushPromises()

    expect(api.create).toHaveBeenCalledWith('prj_1', {
      title: 'Boat ramp',
      x: 304100.457,
      y: 6161050.123,
      z: 3.21,
      crs: 'EPSG:28356',
      siteId: 'site_1',
    })
    expect(document.body.querySelector('[role="dialog"]')).toBeNull()
    expect(wrapper.findAll('.scene-marker')).toHaveLength(2)
    expect(wrapper.text()).toContain('Annotation “Boat ramp” added.')
  })

  it('shows details from a pin and flies to an annotation picked in the list', async () => {
    const { wrapper, fake } = await mountScene()
    const pin = wrapper.get('.scene-marker')
    // Projected with the fake handle: 400 px right and 400 px down, tip at the bottom middle.
    expect(pin.attributes('style')).toContain('translate(380.5px, 359.75px)')
    await pin.trigger('click')
    const details = wrapper.get('[data-testid="scene-annotation-details"]')
    expect(details.text()).toContain('Kiama Blowhole')
    expect(details.text()).toContain('Kiama Harbour')
    expect(details.text()).toContain('12.40 m')

    // A second click on the selected row unselects; a click on an unselected one flies.
    await wrapper.get('[aria-label="Go to Kiama Blowhole"]').trigger('click')
    expect(wrapper.find('[data-testid="scene-annotation-details"]').exists()).toBe(false)
    expect(fake.mock.flyTo).not.toHaveBeenCalled()
    await wrapper.get('[aria-label="Go to Kiama Blowhole"]').trigger('click')
    expect(fake.mock.flyTo).toHaveBeenCalledWith(
      { x: 304000.5, y: 6161200.25, z: 12.4 },
      expect.any(Number),
    )
  })

  it('lets viewers look but not pick, edit or delete', async () => {
    const { wrapper, fake, annotate } = await mountScene(true)
    expect(wrapper.find('[data-testid="annotate-3d"]').exists()).toBe(false)
    annotate.start()
    await nextTick()
    expect(fake.picking()).toBe(false)
    await wrapper.get('.scene-marker').trigger('click')
    expect(wrapper.get('[data-testid="scene-annotation-details"]').text()).not.toContain('Edit')
  })
})
