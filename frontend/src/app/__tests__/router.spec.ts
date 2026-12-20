import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { createMemoryHistory, useRoute } from 'vue-router'

import { client } from '@/api/generated/client.gen'
import { reportUnauthorized } from '@/api/unauthorized'
import { resetAuth } from '@/features/auth/useAuth'
import { apiFetch, setUnauthorizedHandler } from '@/shared/http'

import App from '../App.vue'
import { createAppRouter } from '../router'

// The pages themselves are tested on their own; here they only say where they are.
const page = (name: string) => ({
  default: defineComponent({
    setup() {
      const route = useRoute()
      return () => h('p', { 'data-page': name }, `${name} ${route.fullPath}`)
    },
  }),
})
vi.mock('@/features/home/MapHome.vue', () => page('map'))
vi.mock('@/features/editor/EditorPage.vue', () => page('3d'))
vi.mock('@/features/admin/AdminPage.vue', () => page('admin'))

const EDITOR = { id: 'usr_1', username: 'erin', role: 'editor', impersonator: null }
const VIEWER = { id: 'usr_2', username: 'vic', role: 'viewer', impersonator: null }
const ADMIN = { id: 'usr_3', username: 'ada', role: 'admin', impersonator: null }
type TestUser = typeof EDITOR

function pathOf(input: RequestInfo | URL): string {
  const url = input instanceof Request ? input.url : String(input)
  return new URL(url, 'http://localhost').pathname
}

/** Answers /api/auth/me for the given user (or 401); `other` answers every other call. */
function stubApi(
  user: TestUser | null,
  other: (path: string) => Promise<Response> = () => new Promise<Response>(() => {}),
) {
  const fetchMock = vi.fn<typeof fetch>((input) => {
    const path = pathOf(input)
    if (path === '/api/auth/me') {
      return Promise.resolve(
        user
          ? Response.json({ user })
          : Response.json(
              { error: { code: 'UNAUTHENTICATED', message: 'Sign in' } },
              { status: 401 },
            ),
      )
    }
    return other(path)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

async function mountAt(path: string) {
  const router = createAppRouter(createMemoryHistory())
  await router.push(path)
  await router.isReady()
  const wrapper = mount(App, { global: { plugins: [router] } })
  await flushPromises()
  return { router, wrapper }
}

beforeEach(() => {
  resetAuth()
  // main.ts does this for the app: the generated client reports a 401 like apiFetch.
  reportUnauthorized(client)
})

afterEach(() => {
  setUnauthorizedHandler(null)
  vi.unstubAllGlobals()
})

describe('app routing', () => {
  it('opens the map at the root', async () => {
    stubApi(EDITOR)
    const { router, wrapper } = await mountAt('/')

    expect(router.currentRoute.value.name).toBe('map')
    expect(wrapper.find('[data-page="map"]').exists()).toBe(true)
  })

  it('keeps the project in view in the URL of the map', async () => {
    stubApi(EDITOR)
    const { router, wrapper } = await mountAt('/?project=prj_1')

    expect(router.currentRoute.value.name).toBe('map')
    expect(wrapper.get('[data-page="map"]').text()).toContain('/?project=prj_1')
  })

  it('opens the 3D view of a site', async () => {
    stubApi(VIEWER)
    const { router, wrapper } = await mountAt('/projects/prj_1/sites/site_1')

    expect(router.currentRoute.value.name).toBe('site-editor')
    expect(router.currentRoute.value.params).toEqual({ id: 'prj_1', siteId: 'site_1' })
    expect(wrapper.find('[data-page="3d"]').exists()).toBe(true)
  })

  it('sends the old pages to the map with the matching focus', async () => {
    stubApi(EDITOR)
    const cases: [string, string][] = [
      ['/projects', '/'],
      ['/upload', '/?tab=inspect'],
      ['/projects/prj_1/map', '/?project=prj_1'],
      ['/viewer/abc', '/'],
    ]
    const reached: [string, string][] = []
    for (const [from] of cases) {
      const { router } = await mountAt(from)
      reached.push([from, router.currentRoute.value.fullPath])
    }
    expect(reached).toEqual(cases)
  })

  it('shows the app name, the user and a main navigation with the map link', async () => {
    stubApi(EDITOR)
    const { wrapper } = await mountAt('/')

    const header = wrapper.get('header')
    expect(header.text()).toContain('Point Cloud Explorer')
    expect(header.text()).toContain('erin')
    expect(header.text()).toContain('editor')
    expect(header.find('button[aria-label="Log out"]').exists()).toBe(true)
    const nav = wrapper.get('nav[aria-label="Main"]')
    expect(nav.findAll('a').map((link) => [link.text(), link.attributes('href')])).toEqual([
      ['Map', '/'],
    ])
  })

  it('labels a viewer as a viewer', async () => {
    stubApi(VIEWER)
    const { wrapper } = await mountAt('/')

    expect(wrapper.get('header').text()).toContain('viewer')
  })

  it('links admins to the admin page', async () => {
    stubApi(ADMIN)
    const { router, wrapper } = await mountAt('/')

    const link = wrapper.get('a.admin-link')
    expect(link.attributes('href')).toBe('/admin')
    await router.push('/admin')
    await flushPromises()
    expect(wrapper.find('[data-page="admin"]').exists()).toBe(true)
  })

  it('shows the red bar while an admin acts as someone', async () => {
    stubApi({ ...VIEWER, impersonator: { username: 'ada' } } as unknown as TestUser)
    const { wrapper } = await mountAt('/')

    const bar = wrapper.get('.acting-bar')
    expect(bar.text()).toContain('ada')
    expect(bar.text()).toContain('vic')
    expect(bar.text()).toContain('Stop acting')
  })
})

describe('auth guard', () => {
  it('sends a signed-out visitor to the login page and remembers the target', async () => {
    stubApi(null)
    const { router, wrapper } = await mountAt('/?project=prj_1&focus=site:site_1')

    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query.next).toBe('/?project=prj_1&focus=site:site_1')
    expect(wrapper.text()).toContain('Sign in')
  })

  it('protects the 3D view too', async () => {
    stubApi(null)
    const { router } = await mountAt('/projects/prj_1/sites/site_1')

    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query.next).toBe('/projects/prj_1/sites/site_1')
  })

  it('keeps a signed-in user away from the login page', async () => {
    stubApi(EDITOR)
    const { router } = await mountAt('/login?next=/projects/prj_1/sites/site_1')

    expect(router.currentRoute.value.fullPath).toBe('/projects/prj_1/sites/site_1')
  })

  it('ignores a next target that leaves the site', async () => {
    stubApi(EDITOR)
    const { router } = await mountAt('/login?next=//evil.example')

    expect(router.currentRoute.value.fullPath).toBe('/')
  })

  it('sends the person to the login page when any API call answers 401', async () => {
    let expired = false
    stubApi(EDITOR, () =>
      Promise.resolve(
        expired
          ? Response.json({ error: { code: 'UNAUTHENTICATED' } }, { status: 401 })
          : new Response(null, { status: 500 }),
      ),
    )
    const { router } = await mountAt('/projects/prj_1/sites/site_1')
    expect(router.currentRoute.value.name).toBe('site-editor')

    expired = true
    await apiFetch('/api/projects').catch(() => {})
    await flushPromises()

    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query.next).toBe('/projects/prj_1/sites/site_1')
    expect(router.currentRoute.value.query.ended).toBe('1')
  })
})
