import { onScopeDispose, reactive, type Reactive } from 'vue'

import type { Job } from '@/api/generated'
import { JobWaitError, waitForJob } from '@/api/jobs'
import { describeApiError, describeBuildFailure } from '@/shared/apiErrors'
import { ApiError } from '@/shared/http'

import { buildSite, getSite, type Site } from './api'

export type BuildState = 'idle' | 'starting' | 'queued' | 'running' | 'failed'

export interface Build {
  state: BuildState
  progress: number | null
  error: string | null
}

export interface BuildApi {
  build: typeof buildSite
  get: typeof getSite
}

export interface UseSiteBuildOptions {
  /** Called once a build has ended, well or not, with the site as the server now has it. */
  onFinished: (site: Site) => void
  /** How often a site that is building without a job of ours is looked at again. */
  pollMs?: number
  /** Failed reads in a row before `watchSite` gives up. */
  maxPollErrors?: number
  api?: BuildApi
}

const NETWORK = 'Could not reach the server. Check your connection and try again.'

function jobFailure(job: Job): string {
  if (job.state === 'cancelled') return 'The build was cancelled. Rebuild to try again.'
  if (job.error?.code === 'EMPTY_RESULT') {
    return 'The recipe leaves no points inside this site. Loosen the class filter or the cuts, then rebuild.'
  }
  return describeBuildFailure(job.error?.message ?? null)
}

const idle = (): Build => ({ state: 'idle', progress: null, error: null })

/**
 * Start site builds and follow them, one per site, so a build goes on while another tab is
 * open. `watchSite` covers a site that is already building when the page opens (another tab,
 * another person): without a job to follow, the site itself is read until it is done.
 */
export function useSiteBuild(options: UseSiteBuildOptions) {
  const {
    onFinished,
    pollMs = 2000,
    maxPollErrors = 30,
    api = { build: buildSite, get: getSite },
  } = options
  const builds = reactive(new Map<string, Build>())
  const controllers = new Map<string, AbortController>()

  function of(siteId: string): Reactive<Build> {
    let build = builds.get(siteId)
    if (!build) {
      build = idle()
      builds.set(siteId, build)
    }
    return builds.get(siteId)!
  }

  function fail(build: Build, message: string) {
    build.state = 'failed'
    build.error = message
  }

  function show(build: Build, job: Job) {
    if (job.state === 'queued' || job.state === 'running') build.state = job.state
    build.progress = job.progress
  }

  /**
   * The job is over: read the site again so the page shows its new status, whatever happened.
   * The build state changes only together with the fresh site: switching it first would show
   * the old dataset for a moment, which the server has just deleted.
   */
  async function finish(siteId: string, build: Build, failure: string | null) {
    let site: Site | null = null
    try {
      site = await api.get(siteId)
    } catch {
      // The status is read again the next time the sites load.
    }
    if (failure) fail(build, failure)
    else {
      build.state = 'idle'
      build.progress = null
    }
    if (site) onFinished(site)
  }

  function begin(siteId: string): { build: Reactive<Build>; signal: AbortSignal } | null {
    const build = of(siteId)
    if (build.state !== 'idle' && build.state !== 'failed') return null
    controllers.get(siteId)?.abort()
    const controller = new AbortController()
    controllers.set(siteId, controller)
    build.error = null
    build.progress = null
    return { build, signal: controller.signal }
  }

  async function start(siteId: string): Promise<void> {
    const started = begin(siteId)
    if (!started) return
    const { build, signal } = started
    build.state = 'starting'
    let accepted = false
    try {
      const job = await api.build(siteId, signal)
      accepted = true
      const done = await waitForJob(job, {
        signal,
        // A build of the large Auckland tiles takes about 20 s; give slow machines plenty.
        maxDurationMs: 30 * 60 * 1000,
        onUpdate: (update) => show(build, update),
      })
      if (signal.aborted) return
      await finish(siteId, build, done.state === 'succeeded' ? null : jobFailure(done))
    } catch (caught) {
      if (signal.aborted) return
      if (caught instanceof JobWaitError && caught.reason === 'timeout') {
        return fail(
          build,
          'The build is taking longer than expected. Reload the page later to see the result.',
        )
      }
      // The job could not be followed any more (a restart forgets jobs, a proxy answers 502):
      // the site itself says how the build ended (`interrupted` after a restart).
      if (accepted) {
        build.state = 'idle'
        return void watchSite(siteId)
      }
      // Another tab or person started a build meanwhile: follow that one instead.
      if (caught instanceof ApiError && caught.status === 409 && caught.code === 'CONFLICT') {
        const current = await api.get(siteId).catch(() => null)
        if (current?.status === 'building') {
          build.state = 'idle'
          return void watchSite(siteId)
        }
      }
      fail(build, describeApiError(caught, { subject: 'build' }))
    }
  }

  async function watchSite(siteId: string): Promise<void> {
    const started = begin(siteId)
    if (!started) return
    const { build, signal } = started
    build.state = 'running'
    let errors = 0
    for (;;) {
      await new Promise((resolve) => setTimeout(resolve, pollMs))
      if (signal.aborted) return
      let site: Site
      try {
        site = await api.get(siteId, signal)
        errors = 0
      } catch {
        if (signal.aborted) return
        // A restarting server is unreachable for a while; give up after about a minute.
        if (++errors >= maxPollErrors) return fail(build, NETWORK)
        continue
      }
      if (site.status === 'building') continue
      build.state = 'idle'
      onFinished(site)
      return
    }
  }

  onScopeDispose(() => {
    for (const controller of controllers.values()) controller.abort()
  })

  return { of, start, watchSite }
}
