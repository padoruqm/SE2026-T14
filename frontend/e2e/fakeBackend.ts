import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import type { Page, Route } from '@playwright/test'

// The API is answered in the browser, so the tests cover what the app does with real shapes
// without a backend, PDAL or a GPU.
const path = (file: string) => fileURLToPath(new URL(`./fixtures/${file}`, import.meta.url))
const fixture = (name: string) => JSON.parse(readFileSync(path(`api/${name}.json`), 'utf8'))

const PROJECT = fixture('project')
const FOOTPRINTS = fixture('footprints')
const INSPECTION = fixture('inspect')
const SITES = fixture('sites') as FakeSite[]
const EXPORTS = fixture('exports') as Record<string, unknown>[]
const POINTCLOUD = fixture('pointcloud')
// A tiny 1,600-point octree stands in for the site's build.
const OCTREE_DIR = 'potree'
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
export const READY_SITE = 'site_flat'
export const EMPTY_SITE = 'site_muriwai'

interface FakeSite {
  id: string
  name: string
  layerId: string
  status: string
  datasetId: string | null
  viewerUrl: string | null
  pointCount: number | null
  polygon: [number, number][]
  [key: string]: unknown
}

export type Role = 'admin' | 'editor' | 'viewer'

export interface FakeBackend {
  /** Every write the app sent, as "METHOD /path". */
  writes: string[]
  /** API calls the fake does not know; a test fails on them. */
  unknown: string[]
  /** Octree files Potree asked for. */
  octreeFiles: string[]
  signOut(): void
}

const USERS: Record<string, Role> = { ada: 'admin', erin: 'editor', vic: 'viewer' }

export async function fakeBackend(
  page: Page,
  options: { user?: string | null } = {},
): Promise<FakeBackend> {
  let user = options.user === undefined ? 'erin' : options.user
  let actingAs: string | null = null
  const locks = new Map<string, { heldBy: string; expiresAt: string }>()
  const created: { id: string; name: string }[] = []
  const sites: FakeSite[] = SITES.map((site) => ({ ...site }))
  let nextSite = 1
  const backend: FakeBackend = {
    writes: [],
    unknown: [],
    octreeFiles: [],
    signOut: () => (user = null),
  }

  await page.route(/^https:\/\/(tile\.openstreetmap\.org|server\.arcgisonline\.com)\//, (route) =>
    route.fulfill({ status: 200, body: TILE_PNG, contentType: 'image/png' }),
  )

  const projects = () => [
    { ...PROJECT, siteCount: sites.length, lock: locks.get(PROJECT_ID) ?? null },
    ...created.map(({ id, name }) => ({
      ...PROJECT,
      id,
      name,
      crs: null,
      tileCount: 0,
      siteCount: 0,
      lock: locks.get(id) ?? null,
    })),
  ]

  const footprints = () => ({
    ...FOOTPRINTS,
    features: [
      ...FOOTPRINTS.features,
      ...sites.map((site) => ({
        type: 'Feature',
        geometry: { type: 'Polygon', coordinates: [site.polygon] },
        properties: {
          kind: 'site',
          id: site.id,
          name: site.name,
          status: site.status,
          layerId: site.layerId,
          pointCount: site.pointCount,
        },
      })),
    ],
  })

  const me = () => {
    if (!user) return null
    const shown = actingAs ?? user
    return {
      id: `usr_${shown}`,
      username: shown,
      role: USERS[shown],
      impersonator: actingAs ? { username: user } : null,
    }
  }

  await page.route(
    (url) => url.pathname.startsWith('/api/'),
    async (route: Route) => {
      const request = route.request()
      const { pathname } = new URL(request.url())
      const empty = () => route.fulfill({ status: 204 })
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
        return empty()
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

      if (pathname === '/api/limits') {
        return reply({
          maxUploadBytes: 536_870_912,
          siteWarnPoints: 50_000_000,
          siteMaxPoints: 150_000_000,
          jobTimeoutSeconds: 600,
          jobWorkers: 1,
          minFreeBytes: 5 * 1024 ** 3,
          diskFreeBytes: 380 * 1024 ** 3,
        })
      }
      if (pathname === '/api/exports' && method === 'GET') {
        const url = new URL(request.url())
        const projectId = url.searchParams.get('projectId')
        const siteId = url.searchParams.get('siteId')
        const includeHidden = editor && url.searchParams.get('includeHidden') === 'true'
        return reply(
          EXPORTS.filter(
            (record) =>
              (!projectId || record.projectId === projectId) &&
              (!siteId || record.siteId === siteId) &&
              (includeHidden || record.hidden !== true),
          ),
        )
      }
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
        if (pathname === `${base}/annotations`) return reply([])
        if (pathname === `${base}/footprints`) {
          return reply(
            known.id === PROJECT_ID ? footprints() : { type: 'FeatureCollection', features: [] },
          )
        }
        if (pathname === `${base}/sites` && known.id === PROJECT_ID) {
          if (method === 'POST') {
            if (!editor) return error(403, 'FORBIDDEN')
            const { name, polygon, layerId } = request.postDataJSON() as {
              name: string
              polygon: [number, number][]
              layerId?: string
            }
            const site = {
              ...SITES[1]!,
              id: `site_new_${nextSite++}`,
              name,
              layerId: layerId ?? SITES[1]!.layerId,
              polygon: [...polygon, polygon[0]!],
              status: 'empty',
              datasetId: null,
              viewerUrl: null,
              pointCount: null,
              bounds: null,
            }
            sites.push(site)
            return reply(site, 201)
          }
          return reply(sites)
        }
        if (pathname === `${base}/tiles` && method === 'POST') {
          if (!editor) return error(403, 'FORBIDDEN')
          return reply({ id: 'tile_uploaded', filename: 'uploaded.laz' }, 201)
        }
        if (pathname.startsWith(`${base}/lock`)) {
          if (!editor) return error(403, 'FORBIDDEN')
          if (method === 'DELETE') {
            locks.delete(known.id)
            return empty()
          }
          const lock = { heldBy: current.username, expiresAt: '2026-12-02T10:10:00Z' }
          locks.set(known.id, lock)
          return reply(lock)
        }
      }

      if (/^\/api\/sites\/[^/]+\/estimate$/.test(pathname)) {
        return reply({
          points: 6_000_000,
          tiles: 4,
          areaM2: 280_000,
          level: 'ok',
          warnPoints: 50_000_000,
          maxPoints: 150_000_000,
        })
      }
      const build = /^\/api\/sites\/([^/]+)\/build$/.exec(pathname)
      if (build && method === 'POST') {
        if (!editor) return error(403, 'FORBIDDEN')
        const site = sites.find((item) => item.id === build[1])
        if (!site) return error(404, 'NOT_FOUND')
        site.status = 'building'
        return reply(
          { id: 'job_build', type: 'site-build', state: 'queued', progress: 0, error: null },
          202,
        )
      }
      if (pathname === '/api/job/job_build') {
        for (const site of sites.filter((item) => item.status === 'building')) {
          Object.assign(site, {
            status: 'ready',
            datasetId: POINTCLOUD.id,
            viewerUrl: POINTCLOUD.viewerUrl,
            pointCount: POINTCLOUD.metadata.pointCount,
            bounds: POINTCLOUD.metadata.bounds,
          })
        }
        return reply({
          id: 'job_build',
          type: 'site-build',
          state: 'succeeded',
          progress: 100,
          resultId: POINTCLOUD.id,
          error: null,
        })
      }
      const site = /^\/api\/sites\/([^/]+)$/.exec(pathname)
      if (site) {
        const index = sites.findIndex((item) => item.id === site[1])
        if (index < 0) return error(404, 'NOT_FOUND')
        if (method === 'PATCH') {
          if (!editor) return error(403, 'FORBIDDEN')
          const { name } = request.postDataJSON() as { name: string }
          sites[index] = { ...sites[index]!, name }
        } else if (method === 'DELETE') {
          if (!editor) return error(403, 'FORBIDDEN')
          sites.splice(index, 1)
          return empty()
        }
        return reply(sites[index])
      }
      if (pathname === `/api/pointcloud/${POINTCLOUD.id}`) return reply(POINTCLOUD)
      const file = new RegExp(`^/api/pointcloud/${POINTCLOUD.id}/viewer/(.+)$`).exec(pathname)
      if (file) {
        backend.octreeFiles.push(file[1]!)
        return route.fulfill({ path: path(`${OCTREE_DIR}/${file[1]}`) })
      }

      if (pathname.startsWith('/api/admin/')) {
        if (!user || USERS[user] !== 'admin') return error(403, 'FORBIDDEN')
        if (pathname === '/api/admin/users') {
          return reply(
            Object.entries(USERS).map(([username, role]) => ({
              id: `usr_${username}`,
              username,
              role,
              disabled: false,
              createdAt: '2026-12-01T10:00:00Z',
              lastSeenAt: null,
              online: username === user,
              sessions: username === user ? 1 : 0,
              editing: null,
              contributions: 0,
            })),
          )
        }
        if (pathname === '/api/admin/assets') {
          return reply([
            {
              kind: 'site',
              id: 'site_flat',
              name: 'Flat rock',
              projectId: PROJECT_ID,
              projectName: PROJECT.name,
              sizeBytes: 160_000_000,
              files: 6,
              status: 'ready',
              detail: '6,028,945 points',
              createdBy: 'erin',
              createdAt: '2026-12-02T10:00:00Z',
              link: `/projects/${PROJECT_ID}/sites/site_flat`,
            },
            {
              kind: 'export',
              id: 'exp_1',
              name: 'Flat-rock.laz',
              projectId: PROJECT_ID,
              projectName: PROJECT.name,
              sizeBytes: 40_000_000,
              files: 1,
              status: 'laz',
              detail: 'site Flat rock, orphan: site deleted',
              createdBy: 'erin',
              createdAt: '2026-12-02T11:00:00Z',
              link: '/exports/exp_1',
            },
            {
              kind: 'point cloud',
              id: 'pc_old',
              name: 'old.laz',
              projectId: null,
              projectName: null,
              sizeBytes: 9_000_000,
              files: 4,
              status: 'unreferenced',
              detail: 'Stored, but no site, tile or export uses it',
              createdBy: null,
              createdAt: null,
              link: null,
            },
          ])
        }
        if (pathname === '/api/admin/impersonate') {
          actingAs =
            method === 'POST' ? (request.postDataJSON() as { username: string }).username : null
          return empty()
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
