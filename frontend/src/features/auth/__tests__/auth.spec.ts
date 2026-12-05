import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/shared/http'

import { fetchCurrentUser, login, logout } from '../api'
import { useAuth, resetAuth } from '../useAuth'

const EDITOR = { id: 'usr_1', username: 'erin', role: 'editor' }

function stubFetch(...responses: Array<Response | Error>) {
  const queue = [...responses]
  const fetchMock = vi.fn<typeof fetch>(() => {
    const next = queue.shift() ?? new Response(null, { status: 204 })
    return next instanceof Error ? Promise.reject(next) : Promise.resolve(next)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const unauthenticated = () =>
  Response.json({ error: { code: 'UNAUTHENTICATED', message: 'Sign in' } }, { status: 401 })

beforeEach(() => {
  resetAuth()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('auth api', () => {
  it('posts the credentials and returns the user', async () => {
    const fetchMock = stubFetch(Response.json({ user: EDITOR }))

    await expect(login('erin', 'secret')).resolves.toEqual(EDITOR)

    const [path, init] = fetchMock.mock.calls[0]!
    expect(path).toBe('/api/auth/login')
    expect(init).toMatchObject({ method: 'POST', body: '{"username":"erin","password":"secret"}' })
  })

  it('rejects wrong credentials with the server error', async () => {
    stubFetch(
      Response.json({ error: { code: 'INVALID_CREDENTIALS', message: 'No' } }, { status: 401 }),
    )

    await expect(login('erin', 'bad')).rejects.toMatchObject({
      status: 401,
      code: 'INVALID_CREDENTIALS',
    })
  })

  it('reads the current user and posts the logout', async () => {
    const fetchMock = stubFetch(
      Response.json({ user: EDITOR }),
      new Response(null, { status: 204 }),
    )

    await expect(fetchCurrentUser()).resolves.toEqual(EDITOR)
    await logout()

    expect(fetchMock.mock.calls.map(([path]) => path)).toEqual(['/api/auth/me', '/api/auth/logout'])
  })
})

describe('useAuth', () => {
  it('loads the user once and exposes the role', async () => {
    const fetchMock = stubFetch(Response.json({ user: EDITOR }))
    const auth = useAuth()

    await Promise.all([auth.loadUser(), auth.loadUser()])
    await auth.loadUser()

    expect(fetchMock).toHaveBeenCalledOnce()
    expect(auth.user.value).toEqual(EDITOR)
    expect(auth.isEditor.value).toBe(true)
  })

  it('treats a 401 on startup as signed out and does not ask again', async () => {
    const fetchMock = stubFetch(unauthenticated())
    const auth = useAuth()

    await auth.loadUser()
    await auth.loadUser()

    expect(auth.user.value).toBeNull()
    expect(fetchMock).toHaveBeenCalledOnce()
  })

  it('asks again later when the server was unreachable', async () => {
    const fetchMock = stubFetch(new TypeError('offline'), Response.json({ user: EDITOR }))
    const auth = useAuth()

    await auth.loadUser()
    expect(auth.user.value).toBeNull()
    await auth.loadUser()

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(auth.user.value).toEqual(EDITOR)
  })

  it('sets the user on login and clears it on logout', async () => {
    stubFetch(Response.json({ user: EDITOR }), new Response(null, { status: 204 }))
    const auth = useAuth()

    await auth.login('erin', 'secret')
    expect(auth.user.value).toEqual(EDITOR)

    await auth.logout()
    expect(auth.user.value).toBeNull()
  })

  it('keeps the user when logging out fails', async () => {
    stubFetch(Response.json({ user: EDITOR }), new TypeError('offline'))
    const auth = useAuth()
    await auth.login('erin', 'secret')

    await expect(auth.logout()).rejects.toBeInstanceOf(ApiError)

    expect(auth.user.value).toEqual(EDITOR)
  })
})
