import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import ExportViewerPage from '../ExportViewerPage.vue'
import { getExport } from '../api'
import { exportFixture } from './fixtures'

vi.mock('../api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../api')>()
  return { ...actual, getExport: vi.fn<typeof actual.getExport>() }
})
vi.mock('@/features/viewer/checkWebGL', () => ({ checkWebGL: () => true }))

const getExportMock = vi.mocked(getExport)

describe('ExportViewerPage', () => {
  beforeEach(() => getExportMock.mockReset())

  it('retries loading the export after an error', async () => {
    getExportMock.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(exportFixture())
    const wrapper = mount(ExportViewerPage, {
      props: { id: 'exp_1' },
      global: {
        stubs: {
          LoadingState: true,
          RouterLink: { template: '<a><slot /></a>' },
          ViewerCanvas: true,
        },
      },
    })

    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(true)
    await wrapper.get('button').trigger('click')
    await flushPromises()

    expect(getExportMock).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('Harbour')
    wrapper.unmount()
  })
})
