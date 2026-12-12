import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import type { Page, Route } from '@playwright/test'

// The API is answered in the browser, so the tests cover what the app does with real shapes
// without a backend, PDAL or a GPU.
const fixture = (name: string) =>
  JSON.parse(
    readFileSync(fileURLToPath(new URL(`./fixtures/api/${name}.json`, import.meta.url)), 'utf8'),
  )

const PROJECT = fixture('project')
const FOOTPRINTS = fixture('footprints')
const INSPECTION = fixture('inspect')
const NEW_PROJECT_ID = 'prj_new'
// A 1x1 grey PNG, so the base maps need no internet.
const TILE_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mOcP3/+fwAIoANs0eDiLAAAAABJRU5ErkJggg==',
  'base64',
)

export const PROJECT_ID: string = PROJECT.id
export const PROJECT_NAME: string = PROJECT.name
export const TILE_COUNT: number = PROJECT.tileCount
export const FIRST_TILE: string = FOOTPRINTS.features[0].properties.id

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
  const locks = new Map<string, { heldBy: string; expiresAt: string }>()
  const created: { id: string; name: string }[] = []
  const backend: FakeBackend = { writes: [], unknown: [], signOut: () => (user = null) }

  await page.route(/^https:\/\/(tile\.openstreetmap\.org|server\.arcgisonline\.com)\//, (route) =>
    route.fulfill({ status: 200, body: TILE_PNG, contentType: 'image/png' }),
  )

  const projects = () => [
    { ...PROJECT, lock: locks.get(PROJECT_ID) ?? null },
    ...created.map(({ id, name }) => ({
      ...PROJECT,
      id,
      name,
      crs: null,
      tileCount: 0,
      lock: locks.get(id) ?? null,
    })),
  ]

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
      if (method !== 'GET' && pathname !== '/api/presence') {
        backend.writes.push(`${method} ${pathname}`)
      }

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
      const editor = current.role !== 'viewer'
      if (pathname === '/api/auth/me') return reply({ user: current })
      if (pathname === '/api/presence') {
        return method === 'GET'
          ? reply([
              {
                username: current.username,
                role: current.role,
                online: true,
                lastSeenAt: '2026-12-02T10:00:00Z',
                place: null,
                editing: locks.has(PROJECT_ID)
                  ? { projectId: PROJECT_ID, since: '2026-12-02T10:00:00Z' }
                  : null,
                editingProjects: locks.has(PROJECT_ID)
                  ? [{ projectId: PROJECT_ID, since: '2026-12-02T10:00:00Z' }]
                  : [],
              },
            ])
          : route.fulfill({ status: 204 })
      }

      if (pathname === '/api/limits') return reply({ maxUploadBytes: 536_870_912 })
      if (pathname === '/api/inspect' && method === 'POST') {
        const { files } = request.postDataJSON() as { files: unknown[] }
        return reply({
          files: INSPECTION.files.slice(0, files.length),
          layers: INSPECTION.layers.map((layer: { fileIndexes: number[] }) => ({
            ...layer,
            fileIndexes: layer.fileIndexes.filter((index) => index < files.length),
          })),
        })
      }
      if (pathname === '/api/projects') {
        if (method === 'POST') {
          if (!editor) return error(403, 'FORBIDDEN')
          const { name } = request.postDataJSON() as { name: string }
          created.push({ id: NEW_PROJECT_ID, name })
          return reply(projects().at(-1), 201)
        }
        return reply(projects())
      }
      const known = projects().find(({ id }) => pathname.startsWith(`/api/projects/${id}`))
      if (known) {
        const base = `/api/projects/${known.id}`
        if (pathname === base) return reply(known)
        if (pathname === `${base}/footprints`) {
          return reply(
            known.id === PROJECT_ID ? FOOTPRINTS : { type: 'FeatureCollection', features: [] },
          )
        }
        if (pathname === `${base}/tiles` && method === 'POST') {
          if (!editor) return error(403, 'FORBIDDEN')
          return reply({ id: 'tile_uploaded', filename: 'uploaded.laz' }, 201)
        }
        if (pathname.startsWith(`${base}/lock`)) {
          if (!editor) return error(403, 'FORBIDDEN')
          if (method === 'DELETE') {
            locks.delete(known.id)
            return route.fulfill({ status: 204 })
          }
          const lock = { heldBy: current.username, expiresAt: '2026-12-02T10:10:00Z' }
          locks.set(known.id, lock)
          return reply(lock)
        }
      }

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
