import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

import ViewerPage from '../ViewerPage.vue'
import { checkWebGL } from '../checkWebGL'
import type { PointAttributeInfo } from '../colorModes'
import { mountPotreeViewer, type PotreeViewerHandle } from '../potreeViewer'

vi.mock('../checkWebGL', () => ({ checkWebGL: vi.fn<() => boolean>() }))
vi.mock('../potreeViewer', () => ({
  mountPotreeViewer: vi.fn<typeof mountPotreeViewer>(),
}))

const fetchMock = vi.fn<typeof fetch>()

function jsonResponse(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function pointCloud(status = 'ready') {
  return {
    id: 'pc_1',
    filename: 'survey.las',
    status,
    metadata: { pointCount: 10, bounds: null, crs: null },
  }
}

function handle(): PotreeViewerHandle {
  return {
    dispose: vi.fn<() => void>(),
    resetView: vi.fn<() => void>(),
    setPointSize: vi.fn<(size: number) => void>(),
    setColorMode: vi.fn<(mode: 'rgb' | 'elevation' | 'intensity') => void>(),
    enableMeasure: vi.fn<PotreeViewerHandle['enableMeasure']>(() => () => {}),
    project: vi.fn<PotreeViewerHandle['project']>(() => ({ x: 0, y: 0, visible: false })),
    onUpdate: vi.fn<PotreeViewerHandle['onUpdate']>(() => () => {}),
    applySettings: vi.fn<PotreeViewerHandle['applySettings']>(),
    setBackground: vi.fn<PotreeViewerHandle['setBackground']>(),
    setClassVisibility: vi.fn<PotreeViewerHandle['setClassVisibility']>(),
    getCamera: vi.fn<PotreeViewerHandle['getCamera']>(() => null),
  } as unknown as PotreeViewerHandle
}

async function mountPage() {
  const wrapper = mount(ViewerPage, {
    props: { id: 'pc_1' },
    global: { stubs: { RouterLink: { props: ['to'], template: '<a :href="to"><slot /></a>' } } },
  })
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
  vi.mocked(checkWebGL).mockReturnValue(true)
  vi.mocked(mountPotreeViewer).mockReset()
  vi.mocked(mountPotreeViewer).mockResolvedValue(handle())
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('ViewerPage states', () => {
  it('explains that WebGL is missing and does not start the viewer', async () => {
    vi.mocked(checkWebGL).mockReturnValue(false)
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, pointCloud())))

    const wrapper = await mountPage()

    expect(wrapper.get('[role="alert"]').text()).toContain('WebGL')
    expect(wrapper.get('a').attributes('href')).toBe('/upload')
    expect(mountPotreeViewer).not.toHaveBeenCalled()
  })

  it('shows a loading state while the point cloud is being fetched', async () => {
    fetchMock.mockReturnValue(new Promise(() => {}))

    const wrapper = await mountPage()

    expect(wrapper.get('[role="status"]').text()).toBe('Loading point cloud…')
    expect(mountPotreeViewer).not.toHaveBeenCalled()
  })

  it('shows a not-found page with a link to upload for an unknown id', async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        jsonResponse(404, { error: { code: 'NOT_FOUND', message: 'x', requestId: 'r' } }),
      ),
    )

    const wrapper = await mountPage()

    expect(wrapper.get('[role="alert"]').text()).toContain('Point cloud not found')
    expect(wrapper.get('a').attributes('href')).toBe('/upload')
    expect(wrapper.find('button').exists()).toBe(false)
    expect(mountPotreeViewer).not.toHaveBeenCalled()
  })

  it('shows a network error and retries the request', async () => {
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, pointCloud())))

    const wrapper = await mountPage()
    expect(wrapper.get('[role="alert"]').text()).toContain('Could not reach the server')

    await wrapper.get('[role="alert"] button').trigger('click')
    await flushPromises()

    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(mountPotreeViewer).toHaveBeenCalledOnce()
  })

  it('shows a failure message when the point cloud failed processing', async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, pointCloud('failed'))))

    const wrapper = await mountPage()

    expect(wrapper.get('[role="alert"]').text()).toContain('Processing failed')
    expect(wrapper.get('a').attributes('href')).toBe('/upload')
    expect(mountPotreeViewer).not.toHaveBeenCalled()
  })

  it('mounts the viewer for a ready point cloud', async () => {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, pointCloud())))

    const wrapper = await mountPage()

    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(mountPotreeViewer).toHaveBeenCalledOnce()
  })
})

describe('ViewerPage point budget', () => {
  /** A touch screen as the main pointer, reporting `memoryGb` (undefined: not reported). */
  function touchDevice(memoryGb: number | undefined) {
    vi.stubGlobal(
      'matchMedia',
      vi.fn<(query: string) => Partial<MediaQueryList>>((query) => ({
        matches: query === '(pointer: coarse)',
        media: query,
        addEventListener: () => {},
        removeEventListener: () => {},
      })),
    )
    Object.defineProperty(navigator, 'maxTouchPoints', { value: 5, configurable: true })
    Object.defineProperty(navigator, 'deviceMemory', { value: memoryGb, configurable: true })
  }

  async function startingBudget() {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, pointCloud())))
    await mountPage()
    return vi.mocked(mountPotreeViewer).mock.calls[0]![4]?.settings?.pointBudget
  }

  afterEach(() => {
    Reflect.deleteProperty(navigator, 'maxTouchPoints')
    Reflect.deleteProperty(navigator, 'deviceMemory')
  })

  it('starts a low-memory touch device on the light budget', async () => {
    touchDevice(4)

    expect(await startingBudget()).toBe(300_000)
  })

  it('keeps the standard budget when the device does not report its memory', async () => {
    touchDevice(undefined)

    expect(await startingBudget()).toBe(1_000_000)
  })

  it('keeps the standard budget on a touch device with more than 4 GB', async () => {
    touchDevice(8)

    expect(await startingBudget()).toBe(1_000_000)
  })
})

describe('ViewerPage color mode', () => {
  const noColour = [
    { name: 'rgba', min: [0, 0, 0], max: [0, 0, 0] },
    { name: 'intensity', min: [0], max: [255] },
  ]
  const withColour = [{ name: 'rgba', min: [0, 0, 0], max: [255, 200, 90] }]

  async function mountLoaded(attributes: PointAttributeInfo[]) {
    const viewer = handle()
    vi.mocked(mountPotreeViewer).mockImplementation((_element, _url, _potree, onLoad) => {
      onLoad?.(attributes)
      return Promise.resolve(viewer)
    })
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, pointCloud())))
    const wrapper = await mountPage()
    return { wrapper, viewer }
  }

  it('starts in elevation and disables RGB when the points have no colour', async () => {
    const { wrapper, viewer } = await mountLoaded(noColour)

    expect(wrapper.get<HTMLSelectElement>('select').element.value).toBe('elevation')
    expect(wrapper.get('option[value="rgb"]').attributes('disabled')).toBeDefined()
    expect(viewer.setColorMode).toHaveBeenLastCalledWith('elevation')
  })

  it('keeps RGB as the default when the points have colour', async () => {
    const { wrapper, viewer } = await mountLoaded(withColour)

    expect(wrapper.get<HTMLSelectElement>('select').element.value).toBe('rgb')
    expect(wrapper.get('option[value="rgb"]').attributes('disabled')).toBeUndefined()
    expect(viewer.setColorMode).toHaveBeenLastCalledWith('rgb')
  })

  it('keeps the mode the user chose', async () => {
    const { wrapper, viewer } = await mountLoaded(noColour)

    await wrapper.get('select').setValue('intensity')

    expect(viewer.setColorMode).toHaveBeenLastCalledWith('intensity')
  })
})

describe('ViewerPage layout', () => {
  async function mountReady() {
    fetchMock.mockImplementation(() => Promise.resolve(jsonResponse(200, pointCloud())))
    return mountPage()
  }

  it('names the point cloud by its file and shows the id in muted text', async () => {
    const wrapper = await mountReady()

    expect(wrapper.get('h1').text()).toBe('survey.las')
    expect(wrapper.get('.viewer-id').text()).toBe('pc_1')
  })

  it('puts the controls in a toolbar with a label on every control', async () => {
    const wrapper = await mountReady()
    const toolbar = wrapper.get('.viewer-toolbar')

    expect(toolbar.find('input[type="range"]').exists()).toBe(true)
    expect(toolbar.find('select').exists()).toBe(true)
    expect(toolbar.text()).toContain('Reset view')
    expect(wrapper.get('.viewer-stage').find('input').exists()).toBe(false)
  })

  it('shows each tool in its own tab of the side panel', async () => {
    const wrapper = await mountReady()
    const panel = (id: string) => wrapper.get(`#tabpanel-${id}`)

    expect(panel('info').text()).toContain('Metadata')
    expect(panel('measure').text()).toContain('Measure')
    expect(panel('crop').text()).toContain('Crop region')
    expect(panel('crop').text()).toContain('Crop point cloud')
    expect(panel('download').text()).toContain('Download LAS/LAZ')
  })

  it('collapses and restores the side panel without losing the tools state', async () => {
    const wrapper = await mountReady()
    const toggle = wrapper.get('.panel-toggle')
    const panel = wrapper.get('#side-panel')

    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(toggle.attributes('aria-controls')).toBe('side-panel')
    expect(panel.isVisible()).toBe(true)

    await toggle.trigger('click')

    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(panel.isVisible()).toBe(false)

    await toggle.trigger('click')

    expect(toggle.attributes('aria-expanded')).toBe('true')
    expect(panel.isVisible()).toBe(true)
  })

  it('marks a tool that is switched on on its tab', async () => {
    const wrapper = await mountReady()

    await wrapper.get('#tabpanel-measure button[aria-pressed]').trigger('click')

    expect(wrapper.get('#tab-measure').text()).toContain('(in use)')
  })

  it('shows the classification legend over the canvas only in that mode', async () => {
    const wrapper = await mountReady()
    expect(wrapper.find('.classification-legend').exists()).toBe(false)

    await wrapper.get('.viewer-toolbar select').setValue('classification')

    expect(wrapper.find('.viewer-stage .classification-legend').exists()).toBe(true)
    expect(wrapper.find('#side-panel .classification-legend').exists()).toBe(false)

    await wrapper.get('.viewer-toolbar select').setValue('intensity')

    expect(wrapper.find('.classification-legend').exists()).toBe(false)
  })

  describe('on a narrow viewport', () => {
    let notifyViewportChange: (matches: boolean) => void = () => {}

    function narrowViewport() {
      vi.stubGlobal('matchMedia', (query: string) => ({
        matches: query.includes('max-width: 899px'),
        addEventListener: (_type: string, listener: (event: MediaQueryListEvent) => void) =>
          (notifyViewportChange = (matches) => listener({ matches } as MediaQueryListEvent)),
        removeEventListener: () => {},
      }))
    }

    it('keeps the side panel closed until the Panel button opens it', async () => {
      narrowViewport()
      const wrapper = await mountReady()
      const toggle = wrapper.get('.panel-toggle')

      expect(toggle.attributes('aria-expanded')).toBe('false')
      expect(wrapper.get('#side-panel').attributes('hidden')).toBeDefined()
      expect(wrapper.findAll('[role="tabpanel"]')).toHaveLength(4)

      await toggle.trigger('click')

      expect(toggle.attributes('aria-expanded')).toBe('true')
      expect(wrapper.get('#side-panel').attributes('hidden')).toBeUndefined()
      expect(wrapper.get('#tabpanel-info').attributes('hidden')).toBeUndefined()
    })

    it('follows the viewport when it crosses the breakpoint', async () => {
      narrowViewport()
      const wrapper = await mountReady()
      const toggle = wrapper.get('.panel-toggle')

      notifyViewportChange(false)
      await wrapper.vm.$nextTick()
      expect(toggle.attributes('aria-expanded')).toBe('true')

      notifyViewportChange(true)
      await wrapper.vm.$nextTick()
      expect(toggle.attributes('aria-expanded')).toBe('false')
    })
    it('starts the classification legend collapsed', async () => {
      narrowViewport()
      const wrapper = await mountReady()

      await wrapper.get('.viewer-toolbar select').setValue('classification')

      expect(wrapper.get('.classification-legend .toggle').attributes('aria-expanded')).toBe(
        'false',
      )
    })
  })
})
