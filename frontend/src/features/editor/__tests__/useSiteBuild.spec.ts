import { afterEach, describe, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'

import { ApiError } from '@/shared/http'

import type { Site, SiteJob } from '../api'
import { useSiteBuild, type BuildApi } from '../useSiteBuild'

const queued: SiteJob = {
  id: 'job_1',
  type: 'site-build',
  state: 'queued',
  progress: 0,
  resultId: null,
  error: null,
}

const site = (status: Site['status'], error: string | null = null) =>
  ({ id: 'site_1', status, error, datasetId: 'pc_old' }) as Site

function setup(api: Partial<BuildApi>) {
  const onFinished = vi.fn<(site: Site) => void>()
  const scope = effectScope()
  const builds = scope.run(() =>
    useSiteBuild({
      onFinished,
      pollMs: 1,
      api: {
        build: vi.fn<BuildApi['build']>(() => Promise.resolve(queued)),
        get: vi.fn<BuildApi['get']>(() => Promise.resolve(site('ready'))),
        ...api,
      },
    }),
  )!
  return { builds, onFinished, scope }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('useSiteBuild', () => {
  it('follows the site when the job is lost in a server restart', async () => {
    // The restarted server forgets its jobs and answers 502 meanwhile.
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(() => Promise.resolve(new Response('Bad Gateway', { status: 502 }))),
    )
    const get = vi
      .fn<BuildApi['get']>()
      .mockRejectedValueOnce(new ApiError(0, 'NETWORK_ERROR', 'down'))
      .mockResolvedValueOnce(site('building'))
      .mockResolvedValue(site('failed', 'interrupted'))
    const { builds, onFinished } = setup({ get })

    await builds.start('site_1')
    await vi.waitFor(() => expect(onFinished).toHaveBeenCalled(), { timeout: 4000 })

    expect(onFinished).toHaveBeenCalledWith(site('failed', 'interrupted'))
    expect(builds.of('site_1').state).toBe('idle')
  })

  it('says why a build is refused', async () => {
    const { builds, onFinished } = setup({
      build: () => Promise.reject(new ApiError(409, 'LOCKED', 'Locked', { heldBy: 'alice' })),
    })

    await builds.start('site_1')

    expect(builds.of('site_1')).toMatchObject({
      state: 'failed',
      error: 'alice is editing this project, so changes are not allowed until they leave.',
    })
    expect(onFinished).not.toHaveBeenCalled()
  })

  it('follows a build that someone else started', async () => {
    const get = vi
      .fn<BuildApi['get']>()
      .mockResolvedValueOnce(site('building'))
      .mockResolvedValue(site('ready'))
    const { builds, onFinished } = setup({
      build: () =>
        Promise.reject(
          new ApiError(409, 'CONFLICT', 'A build or export of this site is already running'),
        ),
      get,
    })

    await builds.start('site_1')
    await vi.waitFor(() => expect(onFinished).toHaveBeenCalledWith(site('ready')))
  })

  it('gives up after many failed reads in a row', async () => {
    const onFinished = vi.fn<(site: Site) => void>()
    const scope = effectScope()
    const builds = scope.run(() =>
      useSiteBuild({
        onFinished,
        pollMs: 1,
        maxPollErrors: 3,
        api: {
          build: vi.fn<BuildApi['build']>(),
          get: vi.fn<BuildApi['get']>(() => Promise.reject(new ApiError(0, 'NETWORK', 'x'))),
        },
      }),
    )!

    await builds.watchSite('site_1')

    expect(builds.of('site_1').state).toBe('failed')
    expect(builds.of('site_1').error).toContain('Could not reach the server')
  })
})
