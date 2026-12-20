import { describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'

import type { ExportRecord } from '@/features/exports/api'
import { ApiError } from '@/shared/http'

import type { SiteJob } from '../api'
import { useSiteExport, type ExportApi } from '../useSiteExport'

const job = (state: SiteJob['state'], resultId: string | null = null): SiteJob => ({
  id: 'job_1',
  type: 'export',
  state,
  progress: state === 'succeeded' ? 100 : 0,
  resultId,
  error: state === 'failed' ? { code: 'INTERNAL_ERROR', message: 'The PDAL step failed' } : null,
})

function setup(api: Partial<ExportApi>) {
  const scope = effectScope()
  const exports = scope.run(() =>
    useSiteExport({
      intervalMs: 1,
      api: {
        start: vi.fn<ExportApi['start']>(() => Promise.resolve(job('succeeded', 'exp_1'))),
        get: vi.fn<ExportApi['get']>(() =>
          Promise.resolve({ id: 'exp_1', filename: 'a.laz' } as ExportRecord),
        ),
        ...api,
      },
    }),
  )!
  return { scope, exports }
}

describe('useSiteExport', () => {
  it('starts an export, follows the job and reads the finished export', async () => {
    const start = vi.fn<ExportApi['start']>(() => Promise.resolve(job('queued')))
    const { exports } = setup({ start })
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(() => Promise.resolve(Response.json(job('succeeded', 'exp_1')))),
    )

    const record = await exports.start('site_1', 'laz', 'note')

    expect(start).toHaveBeenCalledWith('site_1', { format: 'laz', note: 'note' }, expect.anything())
    expect(record?.filename).toBe('a.laz')
    expect(exports.of('site_1').state).toBe('done')
    vi.unstubAllGlobals()
  })

  it('reports a failed job and a refused start in words', async () => {
    const failed = setup({ start: () => Promise.resolve(job('failed')) })
    await failed.exports.start('site_1', 'las')
    expect(failed.exports.of('site_1')).toMatchObject({ state: 'failed', result: null })
    expect(failed.exports.of('site_1').error).toContain('The export failed')

    const refused = setup({
      start: () =>
        Promise.reject(new ApiError(409, 'CONFLICT', 'Rebuild the site before exporting')),
    })
    await refused.exports.start('site_1', 'laz')
    expect(refused.exports.of('site_1').error).toContain('Rebuild the site first')
  })

  it('runs one export per site at a time and resets a finished one', async () => {
    let finish: (value: SiteJob) => void = () => {}
    const start = vi.fn<ExportApi['start']>(
      () => new Promise<SiteJob>((resolve) => (finish = resolve)),
    )
    const { exports } = setup({ start })

    const first = exports.start('site_1', 'laz')
    await expect(exports.start('site_1', 'laz')).resolves.toBeNull()
    expect(start).toHaveBeenCalledOnce()

    finish(job('succeeded', 'exp_1'))
    await first
    exports.reset('site_1')
    expect(exports.of('site_1').state).toBe('idle')
  })
})
