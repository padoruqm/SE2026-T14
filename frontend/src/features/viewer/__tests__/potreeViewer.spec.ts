import { describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'

import type { PointAttributeInfo } from '../colorModes'
import { mountPotreeViewer, recordGlobalListeners, type PotreeGlobal } from '../potreeViewer'

function fakePotree() {
  const renderer = {
    domElement: document.createElement('canvas'),
    setAnimationLoop: vi.fn<(callback: null) => void>(),
    dispose: vi.fn<() => void>(),
    forceContextLoss: vi.fn<() => void>(),
  }
  const viewer = {
    renderer,
    scene: { addPointCloud: vi.fn<(pointCloud: unknown) => void>() },
    setPointBudget: vi.fn<(budget: number) => void>(),
    setEDLEnabled: vi.fn<(enabled: boolean) => void>(),
    fitToScreen: vi.fn<() => void>(),
  }
  type Loaded = { pointcloud: unknown }
  let resolveLoad: (value: Loaded) => void = () => {}
  const potree = {
    Viewer: vi.fn<(element: HTMLElement) => typeof viewer>(function (element) {
      element.append(document.createElement('canvas'))
      return viewer
    }),
    loadPointCloud: vi.fn<(url: string) => Promise<Loaded>>(
      () => new Promise((resolve) => (resolveLoad = resolve)),
    ),
  }
  return {
    potree: potree as unknown as PotreeGlobal,
    viewer,
    loaded: (pointcloud: unknown) => resolveLoad({ pointcloud }),
  }
}

function cloud() {
  return {
    material: { size: 1, activeAttributeName: 'rgba' },
    getAttributes: () => ({
      attributes: [
        { name: 'intensity', range: [0, 255] },
        {
          name: 'rgba',
          range: [
            [0, 0, 0],
            [0, 0, 0],
          ],
        },
      ],
    }),
  }
}

describe('mountPotreeViewer', () => {
  it('creates a viewer in the element and adds the loaded point cloud', async () => {
    const { potree, viewer, loaded } = fakePotree()
    const element = document.createElement('div')

    await mountPotreeViewer(element, '/data/pc_1/metadata.json', potree)
    const pointcloud = cloud()
    loaded(pointcloud)
    await flushPromises()

    expect(potree.Viewer).toHaveBeenCalledWith(element)
    expect(potree.loadPointCloud).toHaveBeenCalledWith('/data/pc_1/metadata.json')
    expect(viewer.scene.addPointCloud).toHaveBeenCalledWith(pointcloud)
    expect(viewer.fitToScreen).toHaveBeenCalled()
  })

  it('reports the attributes of the loaded cloud with one value per channel', async () => {
    const { potree, loaded } = fakePotree()
    const onLoad = vi.fn<(attributes: PointAttributeInfo[]) => void>()

    await mountPotreeViewer(document.createElement('div'), '/cloud.json', potree, onLoad)
    expect(onLoad).not.toHaveBeenCalled()
    loaded(cloud())
    await flushPromises()

    expect(onLoad).toHaveBeenCalledExactlyOnceWith([
      { name: 'intensity', min: [0], max: [255] },
      { name: 'rgba', min: [0, 0, 0], max: [0, 0, 0] },
    ])
  })

  it('does not report attributes of a cloud that finishes loading after dispose', async () => {
    const { potree, loaded } = fakePotree()
    const onLoad = vi.fn<(attributes: PointAttributeInfo[]) => void>()
    const handle = await mountPotreeViewer(
      document.createElement('div'),
      '/cloud.json',
      potree,
      onLoad,
    )

    handle.dispose()
    loaded(cloud())
    await flushPromises()

    expect(onLoad).not.toHaveBeenCalled()
  })

  it('stops rendering, releases the WebGL context and empties the element on dispose', async () => {
    const { potree, viewer } = fakePotree()
    const element = document.createElement('div')
    const handle = await mountPotreeViewer(element, '/cloud.json', potree)

    handle.dispose()
    handle.dispose()

    expect(viewer.renderer.setAnimationLoop).toHaveBeenCalledExactlyOnceWith(null)
    expect(viewer.renderer.dispose).toHaveBeenCalledOnce()
    expect(viewer.renderer.forceContextLoss).toHaveBeenCalledOnce()
    expect(element.children).toHaveLength(0)
  })

  it('ignores a point cloud that finishes loading after dispose', async () => {
    const { potree, viewer, loaded } = fakePotree()
    const handle = await mountPotreeViewer(document.createElement('div'), '/cloud.json', potree)

    handle.dispose()
    loaded(cloud())
    await flushPromises()

    expect(viewer.scene.addPointCloud).not.toHaveBeenCalled()
  })

  it('changes point size and color on the loaded cloud without loading it again', async () => {
    const { potree, loaded } = fakePotree()
    const handle = await mountPotreeViewer(document.createElement('div'), '/cloud.json', potree)
    const pointcloud = cloud()
    loaded(pointcloud)
    await flushPromises()

    handle.setPointSize(3)
    handle.setColorMode('elevation')

    expect(pointcloud.material.size).toBe(3)
    expect(pointcloud.material.activeAttributeName).toBe('elevation')
    expect(potree.loadPointCloud).toHaveBeenCalledOnce()
  })

  it('applies settings chosen before the cloud finished loading', async () => {
    const { potree, loaded } = fakePotree()
    const handle = await mountPotreeViewer(document.createElement('div'), '/cloud.json', potree)

    handle.setPointSize(2)
    handle.setColorMode('intensity')
    const pointcloud = cloud()
    loaded(pointcloud)
    await flushPromises()

    expect(pointcloud.material.size).toBe(2)
    expect(pointcloud.material.activeAttributeName).toBe('intensity')
  })

  it('fits the camera to the cloud again on resetView', async () => {
    const { potree, viewer } = fakePotree()
    const handle = await mountPotreeViewer(document.createElement('div'), '/cloud.json', potree)

    handle.resetView()

    expect(viewer.fitToScreen).toHaveBeenCalledOnce()
  })

  describe('releases what Potree keeps globally on dispose (#119)', () => {
    async function mountLoaded() {
      const fake = fakePotree()
      const root = { name: 'r' }
      const pointcloud = { ...cloud(), pcoGeometry: { root } }
      const idleWorker = { onmessage: () => {} }
      const potree = Object.assign(fake.potree, {
        lru: { disposeDescendants: vi.fn<(node: unknown) => void>() },
        _pointcloudTransformVersion: new Map<unknown, unknown>([[pointcloud, {}]]),
        workerPool: { workers: { 'DecoderWorker.js': [idleWorker as unknown as Worker] } },
      })
      const handle = await mountPotreeViewer(document.createElement('div'), '/c.json', potree)
      fake.loaded(pointcloud)
      await flushPromises()
      return { ...fake, potree, handle, root, pointcloud, idleWorker }
    }

    it('frees the loaded nodes and forgets the point cloud', async () => {
      const { potree, handle, root, pointcloud } = await mountLoaded()

      handle.dispose()

      expect(potree.lru.disposeDescendants).toHaveBeenCalledExactlyOnceWith(root)
      expect(potree._pointcloudTransformVersion.has(pointcloud)).toBe(false)
    })

    it('clears the handler of idle decoder workers', async () => {
      const { handle, idleWorker } = await mountLoaded()

      handle.dispose()

      expect(idleWorker.onmessage).toBeNull()
    })

    it("keeps the context-lost event from Potree's listener, which would log it", async () => {
      const { viewer, handle } = await mountLoaded()
      const canvas = viewer.renderer.domElement
      const potreeListener = vi.fn<() => void>()
      canvas.addEventListener('webglcontextlost', potreeListener)

      handle.dispose()
      canvas.dispatchEvent(new Event('webglcontextlost'))
      canvas.dispatchEvent(new Event('webglcontextlost'))

      // Only the first event, the one dispose causes, is stopped.
      expect(potreeListener).toHaveBeenCalledOnce()
    })
  })
})

describe('recordGlobalListeners', () => {
  it('removes the window, document and body listeners added while creating', () => {
    const onResize = vi.fn<() => void>()
    const onKey = vi.fn<() => void>()
    const onDrop = vi.fn<() => void>()
    const { value, remove } = recordGlobalListeners(() => {
      window.addEventListener('resize', onResize)
      document.addEventListener('keydown', onKey, { capture: true })
      document.body.addEventListener('drop', onDrop)
      return 'created'
    })

    window.dispatchEvent(new Event('resize'))
    remove()
    window.dispatchEvent(new Event('resize'))
    document.dispatchEvent(new Event('keydown'))
    document.body.dispatchEvent(new Event('drop'))

    expect(value).toBe('created')
    expect(onResize).toHaveBeenCalledOnce()
    expect(onKey).not.toHaveBeenCalled()
    expect(onDrop).not.toHaveBeenCalled()
  })

  it('leaves listeners added afterwards alone and restores addEventListener', () => {
    const { remove } = recordGlobalListeners(() => null)
    const later = vi.fn<() => void>()
    window.addEventListener('resize', later)

    remove()
    window.dispatchEvent(new Event('resize'))
    window.removeEventListener('resize', later)

    expect(later).toHaveBeenCalledOnce()
    expect(document.addEventListener).toBe(EventTarget.prototype.addEventListener)
    expect(Object.hasOwnProperty.call(document, 'addEventListener')).toBe(false)
  })
})
