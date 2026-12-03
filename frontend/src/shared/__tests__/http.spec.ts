import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiFetch, setUnauthorizedHandler } from '../http'

function stubFetch(response: Response | Error) {
  const fetchMock = vi.fn<typeof fetch>(() =>
    response instanceof Error ? Promise.reject(response) : Promise.resolve(response),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  setUnauthorizedHandler(null)
  vi.unstubAllGlobals()
})

describe('apiFetch', () => {
  it('sends same-origin credentials and returns the parsed body', async () => {
    const fetchMock = stubFetch(Response.json({ ok: true }))

    await expect(apiFetch('/api/thing')).resolves.toEqual({ ok: true })

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/thing',
      expect.objectContaining({ method: 'GET', credentials: 'same-origin' }),
    )
  })

  it('sends a JSON body with its content type', async () => {
    const fetchMock = stubFetch(Response.json({}))

    await apiFetch('/api/thing', { method: 'POST', body: { name: 'A' } })

    const init = fetchMock.mock.calls[0]![1]!
    expect(init.method).toBe('POST')
    expect(init.body).toBe('{"name":"A"}')
    expect(init.headers).toEqual({ 'Content-Type': 'application/json' })
  })

  it('passes keepalive through', async () => {
    const fetchMock = stubFetch(new Response(null, { status: 204 }))

    await apiFetch('/api/thing', { method: 'DELETE', keepalive: true })

    expect(fetchMock.mock.calls[0]![1]!.keepalive).toBe(true)
  })

  it('returns nothing for a 204', async () => {
    stubFetch(new Response(null, { status: 204 }))

    await expect(apiFetch('/api/thing', { method: 'DELETE' })).resolves.toBeUndefined()
  })

  it('throws an ApiError with the status, code, message and details', async () => {
    stubFetch(
      Response.json(
        { error: { code: 'LOCKED', message: 'Locked', details: { heldBy: 'alice' } } },
        { status: 409 },
      ),
    )

    const error = await apiFetch('/api/thing').catch((caught: unknown) => caught)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 409, code: 'LOCKED', message: 'Locked' })
    expect((error as ApiError).heldBy).toBe('alice')
  })

  it('has no holder when the details do not name one', async () => {
    stubFetch(
      Response.json({ error: { code: 'LOCKED', message: 'x', details: {} } }, { status: 409 }),
    )

    const error = (await apiFetch('/api/thing').catch((caught: unknown) => caught)) as ApiError

    expect(error.heldBy).toBeNull()
  })

  it('keeps a generic error when the body is not JSON', async () => {
    stubFetch(new Response('<html>', { status: 502 }))

    await expect(apiFetch('/api/thing')).rejects.toMatchObject({
      status: 502,
      code: 'UNEXPECTED',
    })
  })

  it('reports a network failure as status 0', async () => {
    stubFetch(new TypeError('Failed to fetch'))

    await expect(apiFetch('/api/thing')).rejects.toMatchObject({ status: 0, code: 'NETWORK_ERROR' })
  })

  it('rethrows an abort untouched', async () => {
    const controller = new AbortController()
    const abort = Object.assign(new Error('Aborted'), { name: 'AbortError' })
    stubFetch(abort)
    controller.abort()

    await expect(apiFetch('/api/thing', { signal: controller.signal })).rejects.toBe(abort)
  })

  it('tells the unauthorized handler about a 401', async () => {
    const handler = vi.fn<() => void>()
    setUnauthorizedHandler(handler)
    stubFetch(Response.json({ error: { code: 'UNAUTHENTICATED' } }, { status: 401 }))

    await expect(apiFetch('/api/thing')).rejects.toMatchObject({ status: 401 })

    expect(handler).toHaveBeenCalledOnce()
  })

  it('stays quiet about a 401 when the caller expects it', async () => {
    const handler = vi.fn<() => void>()
    setUnauthorizedHandler(handler)
    stubFetch(Response.json({ error: { code: 'UNAUTHENTICATED' } }, { status: 401 }))

    await expect(apiFetch('/api/thing', { redirectOnUnauthorized: false })).rejects.toBeInstanceOf(
      ApiError,
    )

    expect(handler).not.toHaveBeenCalled()
  })
})
