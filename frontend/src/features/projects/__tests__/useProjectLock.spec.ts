import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { effectScope, nextTick, ref } from 'vue'

import { ApiError } from '@/shared/http'

import { useProjectLock, type LockApi } from '../useProjectLock'

const lockedError = () => new ApiError(409, 'LOCKED', 'Locked', { heldBy: 'alice' })
const notHolderError = () => new ApiError(403, 'NOT_LOCK_HOLDER', 'Not the holder')

function makeApi(overrides: Partial<LockApi> = {}) {
  return {
    acquire: vi.fn<LockApi['acquire']>(() => Promise.resolve({})),
    heartbeat: vi.fn<LockApi['heartbeat']>(() => Promise.resolve({})),
    release: vi.fn<LockApi['release']>(() => Promise.resolve()),
    ...overrides,
  }
}

function setup(api: ReturnType<typeof makeApi>, options: { readonly?: boolean } = {}) {
  const scope = effectScope()
  const lock = scope.run(() =>
    useProjectLock('prj_1', { api, heartbeatMs: 1000, readonly: options.readonly ?? false }),
  )!
  return { scope, lock }
}

beforeEach(() => {
  vi.useFakeTimers()
})

afterEach(() => {
  vi.useRealTimers()
})

describe('useProjectLock', () => {
  it('acquires on enter and reports held', async () => {
    const api = makeApi()
    const { lock } = setup(api)

    expect(lock.state.value).toBe('acquiring')
    await vi.advanceTimersByTimeAsync(0)

    expect(api.acquire).toHaveBeenCalledWith('prj_1')
    expect(lock.state.value).toBe('held')
  })

  it('sends a heartbeat at every interval while held', async () => {
    const api = makeApi()
    setup(api)
    await vi.advanceTimersByTimeAsync(0)

    await vi.advanceTimersByTimeAsync(999)
    expect(api.heartbeat).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)
    expect(api.heartbeat).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(2000)
    expect(api.heartbeat).toHaveBeenCalledTimes(3)
    expect(api.heartbeat).toHaveBeenCalledWith('prj_1')
  })

  it('uses a 60 second heartbeat by default', async () => {
    const api = makeApi()
    const scope = effectScope()
    scope.run(() => useProjectLock('prj_1', { api, readonly: false }))
    await vi.advanceTimersByTimeAsync(0)

    await vi.advanceTimersByTimeAsync(59_999)
    expect(api.heartbeat).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)
    expect(api.heartbeat).toHaveBeenCalledTimes(1)
  })

  it('releases and stops the heartbeat when the scope ends', async () => {
    const api = makeApi()
    const { scope } = setup(api)
    await vi.advanceTimersByTimeAsync(0)

    scope.stop()
    await vi.advanceTimersByTimeAsync(5000)

    expect(api.release).toHaveBeenCalledExactlyOnceWith('prj_1', {})
    expect(api.heartbeat).not.toHaveBeenCalled()
  })

  it('waits for the previous page to release before taking the lock again', async () => {
    const order: string[] = []
    let finishRelease: () => void = () => {}
    const api = makeApi({
      acquire: vi.fn<LockApi['acquire']>(() => {
        order.push('acquire')
        return Promise.resolve({})
      }),
      release: vi.fn<LockApi['release']>(
        () =>
          new Promise<void>((resolve) => {
            order.push('release')
            finishRelease = () => {
              order.push('released')
              resolve()
            }
          }),
      ),
    })
    const first = setup(api)
    await vi.advanceTimersByTimeAsync(0)

    // The map unmounts (release in flight) while the editor mounts.
    first.scope.stop()
    const second = setup(api)
    await vi.advanceTimersByTimeAsync(0)
    expect(order).toEqual(['acquire', 'release'])
    expect(second.lock.state.value).toBe('acquiring')

    finishRelease()
    await vi.advanceTimersByTimeAsync(0)
    expect(order).toEqual(['acquire', 'release', 'released', 'acquire'])
    expect(second.lock.state.value).toBe('held')
    second.scope.stop()
    finishRelease()
    await vi.advanceTimersByTimeAsync(0)
  })

  it('releases a lock that arrives after the scope already ended', async () => {
    let grant: (value: unknown) => void = () => {}
    const api = makeApi({
      acquire: vi.fn<LockApi['acquire']>(() => new Promise((resolve) => (grant = resolve))),
    })
    const { scope } = setup(api)

    scope.stop()
    grant({})
    await vi.advanceTimersByTimeAsync(0)

    expect(api.release).toHaveBeenCalledWith('prj_1')
    expect(api.heartbeat).not.toHaveBeenCalled()
  })

  it('reports lost with the holder when another editor has the lock', async () => {
    const api = makeApi({ acquire: vi.fn<LockApi['acquire']>(() => Promise.reject(lockedError())) })
    const { lock } = setup(api)
    await vi.advanceTimersByTimeAsync(0)

    expect(lock.state.value).toBe('lost')
    expect(lock.heldBy.value).toBe('alice')
    expect(lock.error.value).toBe('Locked')
    await vi.advanceTimersByTimeAsync(5000)
    expect(api.heartbeat).not.toHaveBeenCalled()
  })

  it('does not release a lock it never got', async () => {
    const api = makeApi({ acquire: vi.fn<LockApi['acquire']>(() => Promise.reject(lockedError())) })
    const { scope } = setup(api)
    await vi.advanceTimersByTimeAsync(0)

    scope.stop()

    expect(api.release).not.toHaveBeenCalled()
  })

  it('becomes lost when a heartbeat is refused, and stops beating', async () => {
    const heartbeat = vi.fn<LockApi['heartbeat']>(() => Promise.reject(notHolderError()))
    const api = makeApi({ heartbeat })
    const { lock } = setup(api)
    await vi.advanceTimersByTimeAsync(1000)

    expect(lock.state.value).toBe('lost')
    await vi.advanceTimersByTimeAsync(5000)
    expect(heartbeat).toHaveBeenCalledOnce()
  })

  it('keeps the lock through a network failure and beats again', async () => {
    const heartbeat = vi
      .fn<LockApi['heartbeat']>()
      .mockRejectedValueOnce(new ApiError(0, 'NETWORK_ERROR', 'offline'))
      .mockResolvedValue({})
    const api = makeApi({ heartbeat })
    const { lock } = setup(api)

    await vi.advanceTimersByTimeAsync(1000)
    expect(lock.state.value).toBe('held')
    await vi.advanceTimersByTimeAsync(1000)
    expect(heartbeat).toHaveBeenCalledTimes(2)
    expect(lock.state.value).toBe('held')
  })

  it('takes the lock again on request after it was lost', async () => {
    const acquire = vi
      .fn<LockApi['acquire']>()
      .mockRejectedValueOnce(lockedError())
      .mockResolvedValue({})
    const { lock } = setup(makeApi({ acquire }))
    await vi.advanceTimersByTimeAsync(0)
    expect(lock.state.value).toBe('lost')

    await lock.acquire()

    expect(lock.state.value).toBe('held')
    expect(lock.heldBy.value).toBeNull()
  })

  it('never touches the server for a viewer', async () => {
    const api = makeApi()
    const { lock, scope } = setup(api, { readonly: true })
    await vi.advanceTimersByTimeAsync(5000)
    scope.stop()

    expect(lock.state.value).toBe('readonly')
    expect(api.acquire).not.toHaveBeenCalled()
    expect(api.heartbeat).not.toHaveBeenCalled()
    expect(api.release).not.toHaveBeenCalled()
  })

  it('releases with keepalive when the page is hidden', async () => {
    const api = makeApi()
    const { lock } = setup(api)
    await vi.advanceTimersByTimeAsync(0)

    window.dispatchEvent(new Event('pagehide'))
    await vi.advanceTimersByTimeAsync(5000)

    expect(api.release).toHaveBeenCalledWith('prj_1', { keepalive: true })
    expect(api.heartbeat).not.toHaveBeenCalled()
    expect(lock.state.value).toBe('held')
  })

  it('takes the lock again when a hidden page comes back from the cache', async () => {
    const api = makeApi()
    setup(api)
    await vi.advanceTimersByTimeAsync(0)
    window.dispatchEvent(new Event('pagehide'))

    window.dispatchEvent(Object.assign(new Event('pageshow'), { persisted: true }))
    await vi.advanceTimersByTimeAsync(0)

    expect(api.acquire).toHaveBeenCalledTimes(2)
  })

  it('stops listening to the page events after the scope ends', async () => {
    const api = makeApi()
    const { scope } = setup(api)
    await vi.advanceTimersByTimeAsync(0)
    scope.stop()
    vi.mocked(api.release).mockClear()

    window.dispatchEvent(new Event('pagehide'))

    expect(api.release).not.toHaveBeenCalled()
  })

  it('moves the lock when the project changes', async () => {
    const api = makeApi()
    const id = ref('prj_1')
    const scope = effectScope()
    scope.run(() => useProjectLock(id, { api, readonly: false, heartbeatMs: 1000 }))
    await vi.advanceTimersByTimeAsync(0)

    id.value = 'prj_2'
    await nextTick()
    await vi.advanceTimersByTimeAsync(0)

    expect(api.release).toHaveBeenCalledWith('prj_1', {})
    expect(api.acquire).toHaveBeenLastCalledWith('prj_2')
    await vi.advanceTimersByTimeAsync(1000)
    expect(api.heartbeat).toHaveBeenCalledWith('prj_2')
  })
})
