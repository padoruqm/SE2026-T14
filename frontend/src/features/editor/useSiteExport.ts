import { onScopeDispose, reactive, type Reactive } from 'vue'

import type { Job } from '@/api/generated'
import { JobWaitError, waitForJob } from '@/api/jobs'
import { getExport, type ExportRecord } from '@/features/exports/api'
import { describeApiError } from '@/shared/apiErrors'

import { exportSite, type ExportFormat } from './api'

export type ExportState = 'idle' | 'starting' | 'queued' | 'running' | 'done' | 'failed'

export interface SiteExport {
  state: ExportState
  progress: number | null
  error: string | null
  /** The finished export, once the job has succeeded. */
  result: ExportRecord | null
}

export interface ExportApi {
  start: typeof exportSite
  get: typeof getExport
}

const NETWORK = 'Could not reach the server. Check your connection and try again.'

function jobFailure(job: Job): string {
  if (job.state === 'cancelled') return 'The export was cancelled.'
  if (job.error?.code === 'NOT_FOUND') {
    return 'The site’s 3D data is gone from the server. Rebuild the site, then export again.'
  }
  return 'The export failed. Please try again; if it fails again, rebuild the site first.'
}

const idle = (): SiteExport => ({ state: 'idle', progress: null, error: null, result: null })

/** Start exports of sites and follow their jobs, one at a time per site. */
export function useSiteExport(options: { api?: ExportApi; intervalMs?: number } = {}) {
  const { api = { start: exportSite, get: getExport }, intervalMs } = options
  const exports = reactive(new Map<string, SiteExport>())
  const controllers = new Map<string, AbortController>()

  function of(siteId: string): Reactive<SiteExport> {
    if (!exports.has(siteId)) exports.set(siteId, idle())
    return exports.get(siteId)!
  }

  const busy = (entry: SiteExport) =>
    entry.state === 'starting' || entry.state === 'queued' || entry.state === 'running'

  async function start(
    siteId: string,
    format: ExportFormat,
    note: string | null = null,
  ): Promise<ExportRecord | null> {
    const entry = of(siteId)
    if (busy(entry)) return null
    controllers.get(siteId)?.abort()
    const controller = new AbortController()
    controllers.set(siteId, controller)
    const { signal } = controller
    Object.assign(entry, { state: 'starting', progress: null, error: null, result: null })
    try {
      const job = await api.start(siteId, { format, note }, signal)
      const done = await waitForJob(job, {
        signal,
        intervalMs,
        maxDurationMs: 30 * 60 * 1000,
        onUpdate(update) {
          if (update.state === 'queued' || update.state === 'running') entry.state = update.state
          entry.progress = update.progress
        },
      })
      if (signal.aborted) return null
      if (done.state !== 'succeeded' || !done.resultId) {
        Object.assign(entry, { state: 'failed', error: jobFailure(done) })
        return null
      }
      const record = await api.get(done.resultId, signal)
      Object.assign(entry, { state: 'done', progress: 100, result: record })
      return record
    } catch (caught) {
      if (signal.aborted) return null
      const message =
        caught instanceof JobWaitError
          ? caught.reason === 'timeout'
            ? 'The export is taking longer than expected. Look for it on the Exports page later.'
            : NETWORK
          : describeApiError(caught, { subject: 'site' })
      Object.assign(entry, { state: 'failed', error: message })
      return null
    }
  }

  function reset(siteId: string): void {
    const entry = of(siteId)
    if (!busy(entry)) Object.assign(entry, idle())
  }

  onScopeDispose(() => {
    for (const controller of controllers.values()) controller.abort()
  })

  return { of, start, reset }
}
