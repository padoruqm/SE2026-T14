import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { createMemoryHistory, useRoute } from 'vue-router'

import { client } from '@/api/generated/client.gen'
import { reportUnauthorized } from '@/api/unauthorized'
import { resetAuth } from '@/features/auth/useAuth'
import { setUnauthorizedHandler } from '@/shared/http'

import App from '../App.vue'
import { createAppRouter } from '../router'

vi.mock('@/features/viewer/checkWebGL', () => ({ checkWebGL: vi.fn<() => boolean>(() => true) }))

// The map page is tested on its own; here it only says where it is.
vi.mock('@/features/home/MapHome.vue', () => ({
  default: defineComponent({
    setup() {
      const route = useRoute()
      return () => h('p', { 'data-page': 'map' }, `map ${route.fullPath}`)
    },
  }),
}))

const EDITOR = { id: 'usr_1', username: 'erin', role: 'editor' }
const VIEWER = { id: 'usr_2', username: 'vic', role: 'viewer' }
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

  it('renders the viewer placeholder with the dataset id', async () => {
    stubApi(EDITOR)
    const { wrapper } = await mountAt('/viewer/abc')

    expect(wrapper.text()).toContain('Viewer')
    expect(wrapper.text()).toContain('abc')
  })

  it('requests the metadata of the dataset shown in the viewer', async () => {
    const fetchMock = stubApi(EDITOR)

    const { wrapper } = await mountAt('/viewer/abc')

    expect(wrapper.text()).toContain('Loading point cloud')
    const paths = fetchMock.mock.calls.map(([input]) => pathOf(input as RequestInfo))
    expect(paths).toContain('/api/pointcloud/abc')
  })

  it('shows the app name, the user and a main navigation with the map and upload links', async () => {
    stubApi(EDITOR)
    const { wrapper } = await mountAt('/upload')

    const header = wrapper.get('header')
    expect(header.text()).toContain('Point Cloud Explorer')
    expect(header.text()).toContain('erin')
    expect(header.text()).toContain('editor')
    expect(header.find('button[aria-label="Log out"]').exists()).toBe(true)
    const nav = wrapper.get('nav[aria-label="Main"]')
    expect(nav.findAll('a').map((link) => [link.text(), link.attributes('href')])).toEqual([
      ['Map', '/'],
      ['Upload', '/upload'],
    ])
    expect(wrapper.get('main').text()).toContain('Upload point cloud')
  })

  it('labels a viewer as a viewer', async () => {
    stubApi(VIEWER)
    const { wrapper } = await mountAt('/upload')

    expect(wrapper.get('header').text()).toContain('viewer')
  })
})

describe('auth guard', () => {
  it('sends a signed-out visitor to the login page and remembers the target', async () => {
    stubApi(null)
    const { router, wrapper } = await mountAt('/viewer/abc?x=1')

    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query.next).toBe('/viewer/abc?x=1')
    expect(wrapper.text()).toContain('Sign in')
  })

  it('protects the upload page too', async () => {
    stubApi(null)
    const { router } = await mountAt('/upload')

    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query.next).toBe('/upload')
  })

  it('keeps a signed-in user away from the login page', async () => {
    stubApi(EDITOR)
    const { router } = await mountAt('/login?next=/viewer/abc')

    expect(router.currentRoute.value.fullPath).toBe('/viewer/abc')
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
    const { router } = await mountAt('/viewer/abc')
    expect(router.currentRoute.value.name).toBe('viewer')

    expired = true
    await router.push('/viewer/def')
    await flushPromises()

    expect(router.currentRoute.value.name).toBe('login')
    expect(router.currentRoute.value.query.next).toBe('/viewer/def')
    expect(router.currentRoute.value.query.ended).toBe('1')
  })
})
