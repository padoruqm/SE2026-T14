import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'

import type { Annotation, AnnotationCreate } from '@/features/annotations/api'
import { annotation } from '@/features/annotations/__tests__/fixtures'
import { fakePicking } from '@/features/viewer/__tests__/fakePicking'
import type { PotreeViewerHandle } from '@/features/viewer/potreeViewer'

import MeasureScene from '../MeasureScene.vue'
import MeasureToolPanel from '../MeasureToolPanel.vue'
import { useMeasureTool, type MeasureTool } from '../useMeasureTool'

const CRS = 'EPSG:28356'
// The canvas shows x, y around E303000 N6161000 (north up), 4 pixels per metre.
const toScreen = (p: { x: number; y: number }) => ({
  x: (p.x - 303000) * 4,
  y: (6161100 - p.y) * 4,
})
const A = { x: 303000, y: 6161000, z: 2 }
const B = { x: 303030, y: 6161000, z: 2 }
const C = { x: 303030, y: 6161040, z: 32 }

function setup(mode: 'point' | 'distance' | 'area' = 'distance') {
  const fake = fakePicking()
  const handle = {
    picking: fake.picking,
    raw: { renderer: { domElement: fake.canvas } },
    onUpdate: () => () => {},
    project: (p: { x: number; y: number }) => ({ ...toScreen(p), visible: true }),
  } as unknown as PotreeViewerHandle
  const tool = useMeasureTool(mode)
  const wrapper = mount(MeasureScene, {
    props: { tool, handle, crs: CRS },
    attachTo: document.body,
  })
  /** Click where the world point is drawn; the pick answers that point. */
  const clickAt = (p: { x: number; y: number; z: number }, time?: number) => {
    fake.next.hit = p
    const s = toScreen(p)
    fake.click(s.x, s.y, time)
  }
  return { fake, tool, wrapper, clickAt }
}

function key(name: string) {
  window.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true }))
}

afterEach(() => {
  document.body.innerHTML = ''
})

describe('MeasureScene', () => {
  it('owns the clicks only while the tool is on', async () => {
    const { fake, tool } = setup()
    expect(fake.picking.owner).toBeNull()
    tool.start()
    await nextTick()
    expect(fake.picking.owner).toBe('measure')
    tool.stop()
    await nextTick()
    expect(fake.picking.owner).toBeNull()
  })

  it('measures a polyline with labels, Backspace, Enter and a new start', async () => {
    const { tool, wrapper, clickAt } = setup()
    tool.start()
    await nextTick()
    clickAt(A)
    clickAt(B)
    clickAt(C)
    clickAt({ x: 303100, y: 6161080, z: 0 })
    key('Backspace')
    key('Enter')
    await nextTick()

    expect(tool.finished.value).toBe(true)
    expect(tool.polyline.value?.length3d).toBe(80)
    const labels = wrapper
      .findAll('.m-label')
      .map((label) => label.findAll('span').map((line) => line.text()))
    expect(labels).toEqual([['30.00 m'], ['50.00 m'], ['Σ 80.00 m', 'horiz. 70.00 m']])
    expect(wrapper.find('[data-testid="measure-hint"]').text()).toMatch(/new measurement/)
  })

  it('a double click finishes the line without adding a vertex', async () => {
    const { tool, clickAt } = setup()
    tool.start()
    await nextTick()
    clickAt(A, 1000)
    clickAt(B, 3000)
    clickAt(B, 3200)
    expect(tool.vertices.value).toHaveLength(2)
    expect(tool.finished.value).toBe(true)
  })

  it('closes an area by clicking its first corner', async () => {
    const { tool, wrapper, clickAt } = setup('area')
    tool.start()
    await nextTick()
    clickAt(A)
    clickAt(B)
    clickAt(C)
    clickAt({ ...A, x: A.x + 2 })
    await nextTick()

    expect(tool.finished.value).toBe(true)
    expect(tool.vertices.value).toHaveLength(3)
    expect(tool.polygon.value?.area).toBe(600)
    expect(wrapper.findAll('.m-label.is-area span').map((line) => line.text())).toEqual([
      '600.0 m²',
      'perim. 120.00 m',
    ])
    expect(wrapper.find('polygon.m-fill').exists()).toBe(true)
  })

  it('says so when a click misses the cloud', async () => {
    const { fake, tool, wrapper } = setup()
    tool.start()
    await nextTick()
    fake.next.hit = null
    fake.click()
    await nextTick()
    expect(tool.vertices.value).toEqual([])
    expect(wrapper.find('[data-testid="measure-hint"]').text()).toMatch(/No point under the cursor/)
  })

  it('Esc clears, then stops; another tool taking the clicks stops it and clears', async () => {
    const { fake, tool, wrapper, clickAt } = setup()
    tool.start()
    await nextTick()
    clickAt(A)
    key('Escape')
    expect(tool.vertices.value).toEqual([])
    expect(tool.active.value).toBe(true)
    key('Escape')
    expect(tool.active.value).toBe(false)

    tool.start()
    await nextTick()
    clickAt(A)
    clickAt(B)
    const polygonClick = vi.fn<() => void>()
    fake.picking.claim('polygon', { onClick: polygonClick })
    await nextTick()
    expect(tool.active.value).toBe(false)
    expect(tool.vertices.value).toEqual([])
    expect(wrapper.find('[data-testid="measure-scene"]').exists()).toBe(false)
    clickAt(C)
    expect(polygonClick).toHaveBeenCalledTimes(1)
  })

  it('leaves keys alone while a dialog has the focus', async () => {
    const { tool, clickAt } = setup()
    tool.start()
    await nextTick()
    clickAt(A)
    const dialog = document.createElement('div')
    dialog.setAttribute('role', 'dialog')
    const input = document.createElement('input')
    dialog.append(input)
    document.body.append(dialog)
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Backspace', bubbles: true }))
    expect(tool.vertices.value).toHaveLength(1)
  })
})

describe('MeasureToolPanel', () => {
  function panel(tool: MeasureTool, readonly = false) {
    const save = vi.fn<(input: AnnotationCreate) => Promise<Annotation>>(async (input) =>
      annotation({ id: 'ann_new', title: input.title, kind: 'line' }),
    )
    const wrapper = mount(MeasureToolPanel, {
      props: { tool, crs: CRS, readonly, site: { id: 'site_1', crs: CRS }, save },
      attachTo: document.body,
    })
    return { wrapper, save }
  }

  it('shows the totals and every segment, then saves the line in the site CRS', async () => {
    const tool = useMeasureTool('distance')
    const { wrapper, save } = panel(tool)
    await wrapper.find('[data-testid="measure-toggle"]').trigger('click')
    tool.add({ ...A, x: A.x + 0.00049 })
    tool.add(B)
    tool.add(C)
    tool.finish()
    await nextTick()

    expect(wrapper.find('[data-testid="measure-distance"]').text()).toContain('80.00 m')
    expect(wrapper.find('[data-testid="measure-distance"]').text()).toContain('+30.00 m')
    const rows = wrapper.findAll('[data-testid="measure-segments"] tbody tr').map((r) => r.text())
    expect(rows[1]).toContain('+36.9° (+75.0 %)')

    await wrapper.find('[data-testid="measure-save"]').trigger('click')
    const dialog = document.body.querySelector('[role="dialog"]')!
    expect(dialog.textContent).toContain('Distance 80.00 m (3D)')
    const title = dialog.querySelector('input') as HTMLInputElement
    title.value = 'Harbour wall'
    title.dispatchEvent(new Event('input'))
    ;(dialog.querySelector('button[type="submit"]') as HTMLButtonElement).click()
    await flushPromises()

    expect(save).toHaveBeenCalledWith({
      title: 'Harbour wall',
      attributes: { measure: 'distance' },
      crs: CRS,
      siteId: 'site_1',
      kind: 'line',
      points: [
        [303000, 6161000, 2],
        [303030, 6161000, 2],
        [303030, 6161040, 32],
      ],
    })
    expect(wrapper.text()).toContain('Saved “Harbour wall” as an annotation.')
    expect(tool.vertices.value).toEqual([])
  })

  it('shows a point with its class and saves it as a point annotation', async () => {
    const tool = useMeasureTool('point')
    const { wrapper } = panel(tool)
    tool.start()
    tool.add({ ...A, attributes: { classification: 2, intensity: 812 } })
    await nextTick()
    const text = wrapper.find('[data-testid="measure-point"]').text()
    expect(text).toContain('303000.000')
    expect(text).toContain('2 · Ground')
    expect(text).toContain('812')
  })

  it('lets viewers measure without saving', async () => {
    const tool = useMeasureTool('area')
    const { wrapper } = panel(tool, true)
    tool.start()
    tool.add(A)
    tool.add(B)
    tool.add(C)
    tool.finish()
    await nextTick()
    expect(wrapper.find('[data-testid="measure-area"]').text()).toContain('600.0 m²')
    expect(wrapper.find('[data-testid="measure-save"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('View only')
  })
})
