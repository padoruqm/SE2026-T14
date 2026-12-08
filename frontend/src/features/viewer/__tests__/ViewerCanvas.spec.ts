import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

import ViewerCanvas from '../ViewerCanvas.vue'
import { mountPotreeViewer, type PotreeViewerHandle } from '../potreeViewer'

vi.mock('../potreeViewer', () => ({
  mountPotreeViewer: vi.fn<(element: HTMLElement, url: string) => Promise<PotreeViewerHandle>>(),
}))

function handle() {
  return {
    dispose: vi.fn<() => void>(),
    resetView: vi.fn<() => void>(),
    setPointSize: vi.fn<(size: number) => void>(),
    setColorMode: vi.fn<(mode: 'rgb' | 'elevation' | 'intensity') => void>(),
    setBackground: vi.fn<(background: string) => void>(),
    setClassVisibility: vi.fn<(visibility: unknown) => void>(),
    getCamera: vi.fn<() => null>(() => null),
  }
}

function mountCanvas() {
  return mount(ViewerCanvas, { props: { url: '/m.json', pointSize: 2, colorMode: 'rgb' } })
}

beforeEach(() => {
  vi.mocked(mountPotreeViewer).mockReset()
})

describe('ViewerCanvas', () => {
  it('shows an error with retry instead of an empty canvas when loading fails', async () => {
    vi.mocked(mountPotreeViewer).mockRejectedValue(new Error('404'))

    const wrapper = mountCanvas()
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('could not be loaded')
    expect(wrapper.get('[role="alert"] button').text()).toBe('Try again')
  })

  it('retries loading and clears the error on success', async () => {
    const loaded = handle()
    vi.mocked(mountPotreeViewer).mockRejectedValueOnce(new Error('404'))
    vi.mocked(mountPotreeViewer).mockResolvedValueOnce(loaded as unknown as PotreeViewerHandle)

    const wrapper = mountCanvas()
    await flushPromises()
    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()

    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(mountPotreeViewer).toHaveBeenCalledTimes(2)
    expect(loaded.setPointSize).toHaveBeenCalledWith(2)
  })

  it('shows an error and closes the viewer when the point cloud fails to load after mounting', async () => {
    const loaded = handle()
    let onLoadError: ((error: unknown) => void) | undefined
    vi.mocked(mountPotreeViewer).mockImplementation(
      async (_element, _url, _potree, _onLoad, options) => {
        onLoadError = options?.onLoadError
        return loaded as unknown as PotreeViewerHandle
      },
    )

    // With settings, as on the viewer page, so the close is announced with `release`.
    const wrapper = mount(ViewerCanvas, {
      props: { url: '/m.json', pointSize: 2, colorMode: 'rgb', settings: {} },
    })
    await flushPromises()
    expect(wrapper.emitted('ready')).toHaveLength(1)
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)

    onLoadError?.(new Error('404'))
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('could not be loaded')
    expect(wrapper.emitted('release')).toEqual([[null]])
    expect(loaded.dispose).toHaveBeenCalledOnce()
    wrapper.unmount()
    expect(loaded.dispose).toHaveBeenCalledOnce()
  })

  it('shows an error when the point cloud fails before mounting finishes', async () => {
    const loaded = handle()
    vi.mocked(mountPotreeViewer).mockImplementation(
      async (_element, _url, _potree, _onLoad, options) => {
        options?.onLoadError?.(new Error('404'))
        return loaded as unknown as PotreeViewerHandle
      },
    )

    const wrapper = mountCanvas()
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('could not be loaded')
    expect(wrapper.emitted('ready')).toBeUndefined()
    expect(loaded.dispose).toHaveBeenCalledOnce()
  })

  it('disposes the viewer on unmount', async () => {
    const loaded = handle()
    vi.mocked(mountPotreeViewer).mockResolvedValue(loaded as unknown as PotreeViewerHandle)

    const wrapper = mountCanvas()
    await flushPromises()
    wrapper.unmount()

    expect(loaded.dispose).toHaveBeenCalledOnce()
  })
})
