import {
  getCurrentScope,
  onScopeDispose,
  readonly as readonlyRef,
  ref,
  toValue,
  watch,
  type MaybeRefOrGetter,
} from 'vue'

import { useAuth } from '@/features/auth/useAuth'
import { ApiError } from '@/shared/http'

import { acquireLock, heartbeatLock, releaseLock } from './api'

export type LockState = 'acquiring' | 'held' | 'lost' | 'readonly'

export const HEARTBEAT_INTERVAL_MS = 60_000

export interface LockApi {
  acquire: (projectId: string) => Promise<unknown>
  heartbeat: (projectId: string) => Promise<unknown>
  release: (projectId: string, options?: { keepalive?: boolean }) => Promise<void>
}

export interface UseProjectLockOptions {
  /** Viewers never take the lock. Defaults to "not an editor". */
  readonly?: MaybeRefOrGetter<boolean>
  heartbeatMs?: number
  api?: LockApi
}

// A release still in flight, per project. Going from the map to the editor unmounts one page
// (release) and mounts the next (acquire) at once; if the release reached the server last it
// would drop the lock the new page just took. So an acquire waits for it.
const pendingReleases = new Map<string, Promise<void>>()

const defaultApi: LockApi = {
  acquire: acquireLock,
  heartbeat: heartbeatLock,
  release: releaseLock,
}

/**
 * Hold the project lock while the calling component or scope is alive: take it on enter,
 * renew it every minute, release it on leave and when the page is hidden. A refused or lost
 * lock sets `state` to `lost` (with `heldBy` when another editor has it) so the page can warn.
 */
export function useProjectLock(
  projectId: MaybeRefOrGetter<string>,
  options: UseProjectLockOptions = {},
) {
  const { heartbeatMs = HEARTBEAT_INTERVAL_MS, api = defaultApi } = options
  const auth = useAuth()
  const isReadonly = () => toValue(options.readonly ?? (() => !auth.isEditor.value))

  const state = ref<LockState>(isReadonly() ? 'readonly' : 'acquiring')
  const heldBy = ref<string | null>(null)
  const error = ref<string | null>(null)

  let timer: ReturnType<typeof setInterval> | null = null
  let holding: string | null = null
  let attempt = 0

  function stopTimer() {
    if (timer !== null) clearInterval(timer)
    timer = null
  }

  function lose(caught: unknown) {
    stopTimer()
    holding = null
    state.value = 'lost'
    heldBy.value = caught instanceof ApiError ? caught.heldBy : null
    error.value = caught instanceof Error ? caught.message : 'The project lock was lost.'
  }

  async function beat(id: string) {
    try {
      await api.heartbeat(id)
    } catch (caught) {
      // An unreachable server is retried on the next beat; anything else means the lock is gone.
      if (caught instanceof ApiError && caught.status === 0) return
      if (holding === id) lose(caught)
    }
  }

  async function acquire() {
    const id = toValue(projectId)
    const mine = ++attempt
    stopTimer()
    heldBy.value = null
    error.value = null
    if (isReadonly()) {
      state.value = 'readonly'
      return
    }
    state.value = 'acquiring'
    try {
      const pending = pendingReleases.get(id)
      if (pending) {
        await pending
        if (mine !== attempt) return
      }
      await api.acquire(id)
    } catch (caught) {
      if (mine === attempt) lose(caught)
      return
    }
    if (mine !== attempt) {
      void api.release(id).catch(() => {})
      return
    }
    holding = id
    state.value = 'held'
    timer = setInterval(() => void beat(id), heartbeatMs)
  }

  /** Give the lock back. `keepalive` lets the request outlive a closing page. */
  async function release(releaseOptions: { keepalive?: boolean } = {}) {
    attempt += 1
    stopTimer()
    const id = holding
    holding = null
    if (id === null) return
    const pending = api.release(id, releaseOptions).catch(() => {
      // The lease expires on its own after ten minutes.
    })
    pendingReleases.set(id, pending)
    await pending
    if (pendingReleases.get(id) === pending) pendingReleases.delete(id)
  }

  let releasedOnHide = false

  function onPageHide() {
    if (holding === null) return
    releasedOnHide = true
    void release({ keepalive: true })
  }

  function onPageShow(event: PageTransitionEvent) {
    if (!event.persisted || !releasedOnHide) return
    releasedOnHide = false
    void acquire()
  }

  if (typeof window !== 'undefined') {
    window.addEventListener('pagehide', onPageHide)
    window.addEventListener('pageshow', onPageShow)
  }

  watch(
    () => toValue(projectId),
    () => {
      if (holding !== null) void release()
      void acquire()
    },
  )

  void acquire()

  const stop = () => {
    if (typeof window !== 'undefined') {
      window.removeEventListener('pagehide', onPageHide)
      window.removeEventListener('pageshow', onPageShow)
    }
    void release()
  }
  if (getCurrentScope()) onScopeDispose(stop)

  return {
    state: readonlyRef(state),
    heldBy: readonlyRef(heldBy),
    error: readonlyRef(error),
    acquire,
    release,
    stop,
  }
}
