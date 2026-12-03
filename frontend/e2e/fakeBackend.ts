import type { Page, Route } from '@playwright/test'

// The API is answered in the browser, so the tests cover what the app does with real shapes
// without a backend, PDAL or a GPU.
export type Role = 'editor' | 'viewer'

export interface FakeBackend {
  /** Every write the app sent, as "METHOD /path". */
  writes: string[]
  /** API calls the fake does not know; a test fails on them. */
  unknown: string[]
  signOut(): void
}

const USERS: Record<string, Role> = { erin: 'editor', vic: 'viewer' }

export async function fakeBackend(
  page: Page,
  options: { user?: string | null } = {},
): Promise<FakeBackend> {
  let user = options.user === undefined ? 'erin' : options.user
  const backend: FakeBackend = { writes: [], unknown: [], signOut: () => (user = null) }

  const me = () => (user ? { id: `usr_${user}`, username: user, role: USERS[user] } : null)

  await page.route(
    (url) => url.pathname.startsWith('/api/'),
    async (route: Route) => {
      const request = route.request()
      const { pathname } = new URL(request.url())
      const method = request.method()
      const reply = (body: unknown, status = 200) => route.fulfill({ status, json: body })
      const error = (status: number, code: string) =>
        reply({ error: { code, message: code } }, status)
      if (method !== 'GET') backend.writes.push(`${method} ${pathname}`)

      if (pathname === '/api/auth/login') {
        const { username, password } = request.postDataJSON() as Record<string, string>
        if (!USERS[username] || password !== `${username}-pw`) {
          return error(401, 'INVALID_CREDENTIALS')
        }
        user = username
        return reply({ user: me() })
      }
      if (pathname === '/api/auth/logout') {
        user = null
        return route.fulfill({ status: 204 })
      }
      const current = me()
      if (!current) return error(401, 'UNAUTHENTICATED')
      if (pathname === '/api/auth/me') return reply({ user: current })

      backend.unknown.push(`${method} ${pathname}`)
      return error(404, 'NOT_FOUND')
    },
  )
  return backend
}

export async function signIn(page: Page, username: string): Promise<void> {
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Password').fill(`${username}-pw`)
  await page.getByRole('button', { name: 'Sign in' }).click()
}
