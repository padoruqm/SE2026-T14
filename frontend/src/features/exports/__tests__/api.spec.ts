import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  deleteExport,
  downloadHref,
  getExport,
  listExports,
  setExportHidden,
  sortNewestFirst,
} from '../api'
import { exportRecord } from './fixtures'

function stubFetch(response: Response = Response.json([])) {
  const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(response.clone()))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function lastCall(fetchMock: ReturnType<typeof stubFetch>) {
  const [path, init] = fetchMock.mock.calls[fetchMock.mock.calls.length - 1]!
  return {
    path,
    method: init?.method,
    body: typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body,
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('exports api', () => {
  it('lists every export, or one project, site or the hidden ones', async () => {
    const fetchMock = stubFetch(Response.json([exportRecord()]))

    await expect(listExports()).resolves.toEqual([exportRecord()])
    expect(lastCall(fetchMock)).toMatchObject({ path: '/api/exports', method: 'GET' })

    await listExports({ projectId: 'prj 1', siteId: 'site_1', includeHidden: true })
    expect(lastCall(fetchMock).path).toBe(
      '/api/exports?projectId=prj+1&siteId=site_1&includeHidden=true',
    )
  })

  it('reads one export', async () => {
    const fetchMock = stubFetch(Response.json(exportRecord()))
    await expect(getExport('exp_1')).resolves.toMatchObject({ filename: expect.any(String) })
    expect(lastCall(fetchMock).path).toBe('/api/exports/exp_1')
  })

  it('hides with a PATCH of only the flag and deletes with a DELETE', async () => {
    let fetchMock = stubFetch(Response.json(exportRecord({ hidden: true })))
    await setExportHidden('exp_1', true)
    expect(lastCall(fetchMock)).toEqual({
      path: '/api/exports/exp_1',
      method: 'PATCH',
      body: { hidden: true },
    })

    fetchMock = stubFetch(new Response(null, { status: 204 }))
    await expect(deleteExport('exp_1')).resolves.toBeUndefined()
    expect(lastCall(fetchMock)).toMatchObject({ path: '/api/exports/exp_1', method: 'DELETE' })
  })

  it('turns the 409 of a project held by someone else into an ApiError', async () => {
    stubFetch(
      Response.json(
        { error: { code: 'LOCKED', message: 'Locked', details: { heldBy: 'alice' } } },
        { status: 409 },
      ),
    )
    await expect(deleteExport('exp_1')).rejects.toMatchObject({ status: 409, heldBy: 'alice' })
  })

  it('links the download to the server path and sorts newest first', () => {
    expect(downloadHref(exportRecord())).toMatch(/\/api\/exports\/exp_1\/download$/)
    const sorted = sortNewestFirst([
      exportRecord({ id: 'exp_a', createdAt: '2026-12-01T00:00:00Z' }),
      exportRecord({ id: 'exp_c', createdAt: '2026-12-03T00:00:00Z' }),
      exportRecord({ id: 'exp_b', createdAt: '2026-12-02T00:00:00Z' }),
    ])
    expect(sorted.map((record) => record.id)).toEqual(['exp_c', 'exp_b', 'exp_a'])
  })
})
