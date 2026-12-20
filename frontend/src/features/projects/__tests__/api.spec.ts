import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  acquireLock,
  createProject,
  getProject,
  heartbeatLock,
  listProjects,
  releaseLock,
  updateProject,
} from '../api'

const LOCK = { heldBy: 'erin', expiresAt: '2026-12-02T10:10:00Z' }

function stubFetch(response: Response = Response.json({})) {
  const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(response.clone()))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function lastCall(fetchMock: ReturnType<typeof stubFetch>) {
  const [path, init] = fetchMock.mock.calls[fetchMock.mock.calls.length - 1]!
  return { path, method: init?.method, body: init?.body, keepalive: init?.keepalive }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('projects api', () => {
  it('lists projects', async () => {
    const fetchMock = stubFetch(Response.json([{ id: 'prj_1' }]))

    await expect(listProjects()).resolves.toEqual([{ id: 'prj_1' }])

    expect(lastCall(fetchMock)).toMatchObject({ path: '/api/projects', method: 'GET' })
  })

  it('creates a project with its name', async () => {
    const fetchMock = stubFetch(Response.json({ id: 'prj_1' }, { status: 201 }))

    await createProject('Kurnell')

    expect(lastCall(fetchMock)).toMatchObject({
      path: '/api/projects',
      method: 'POST',
      body: '{"name":"Kurnell"}',
    })
  })

  it('reads and patches one project', async () => {
    const fetchMock = stubFetch()

    await getProject('prj_1')
    expect(lastCall(fetchMock)).toMatchObject({ path: '/api/projects/prj_1', method: 'GET' })

    await updateProject('prj_1', { status: 'paused' })
    expect(lastCall(fetchMock)).toMatchObject({
      path: '/api/projects/prj_1',
      method: 'PATCH',
      body: '{"status":"paused"}',
    })
  })

  it('takes, renews and releases the lock on the lock routes', async () => {
    const fetchMock = stubFetch(Response.json(LOCK))

    await expect(acquireLock('prj_1')).resolves.toEqual(LOCK)
    expect(lastCall(fetchMock)).toMatchObject({ path: '/api/projects/prj_1/lock', method: 'POST' })

    await heartbeatLock('prj_1')
    expect(lastCall(fetchMock)).toMatchObject({
      path: '/api/projects/prj_1/lock/heartbeat',
      method: 'POST',
    })

    fetchMock.mockImplementation(() => Promise.resolve(new Response(null, { status: 204 })))
    await releaseLock('prj_1')
    expect(lastCall(fetchMock)).toMatchObject({
      path: '/api/projects/prj_1/lock',
      method: 'DELETE',
      keepalive: undefined,
    })
  })

  it('can release with keepalive for a closing page', async () => {
    const fetchMock = stubFetch(new Response(null, { status: 204 }))

    await releaseLock('prj_1', { keepalive: true })

    expect(lastCall(fetchMock).keepalive).toBe(true)
  })

  it('escapes the project id in the path', async () => {
    const fetchMock = stubFetch()

    await getProject('a/b')

    expect(lastCall(fetchMock).path).toBe('/api/projects/a%2Fb')
  })
})
