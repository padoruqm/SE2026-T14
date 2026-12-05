import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'

import { installAuth } from '../guard'
import LoginPage from '../LoginPage.vue'
import { resetAuth } from '../useAuth'

const EDITOR = { id: 'usr_1', username: 'erin', role: 'editor' }

async function mountLogin(next?: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/login', name: 'login', component: LoginPage, meta: { public: true } },
      { path: '/projects', component: { template: '<p>projects page</p>' } },
      { path: '/upload', component: { template: '<p>upload page</p>' } },
    ],
  })
  installAuth(router)
  await router.push(next ? `/login?next=${next}` : '/login')
  await router.isReady()
  const wrapper = mount(LoginPage, { global: { plugins: [router] } })
  return { router, wrapper }
}

async function fill(wrapper: Awaited<ReturnType<typeof mountLogin>>['wrapper'], user = 'erin') {
  await wrapper.get('input[name="username"]').setValue(user)
  await wrapper.get('input[name="password"]').setValue('secret')
}

function stubLogin(login: () => Promise<Response>) {
  const fetchMock = vi.fn<typeof fetch>((input) => {
    if (String(input) === '/api/auth/me') {
      return Promise.resolve(Response.json({ error: { code: 'UNAUTHENTICATED' } }, { status: 401 }))
    }
    return login()
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

beforeEach(() => {
  resetAuth()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('LoginPage', () => {
  it('has labelled username and password fields and a disabled submit while empty', async () => {
    stubLogin(() => Promise.resolve(Response.json({ user: EDITOR })))
    const { wrapper } = await mountLogin()

    expect(wrapper.get('label:nth-of-type(1)').text()).toContain('Username')
    expect(wrapper.get('input[name="password"]').attributes('type')).toBe('password')
    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
  })

  it('signs in and follows the next target', async () => {
    const fetchMock = stubLogin(() => Promise.resolve(Response.json({ user: EDITOR })))
    const { router, wrapper } = await mountLogin('/upload')

    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    const loginCall = fetchMock.mock.calls.find(([path]) => String(path) === '/api/auth/login')!
    expect(loginCall[1]?.body).toBe('{"username":"erin","password":"secret"}')
    expect(router.currentRoute.value.fullPath).toBe('/upload')
  })

  it('goes to the map when there is no next target', async () => {
    stubLogin(() => Promise.resolve(Response.json({ user: EDITOR })))
    const { router, wrapper } = await mountLogin()

    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(router.currentRoute.value.fullPath).toBe('/')
  })

  it('disables the form while the request is running', async () => {
    let finish: (response: Response) => void = () => {}
    stubLogin(() => new Promise<Response>((resolve) => (finish = resolve)))
    const { wrapper } = await mountLogin()

    await fill(wrapper)
    await wrapper.get('form').trigger('submit')

    expect(wrapper.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('input[name="username"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('input[name="password"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('button[type="submit"]').text()).toContain('Signing in')

    finish(Response.json({ user: EDITOR }))
    await flushPromises()
  })

  it('shows a clear error for wrong credentials and keeps the user name', async () => {
    stubLogin(() =>
      Promise.resolve(
        Response.json({ error: { code: 'INVALID_CREDENTIALS', message: 'x' } }, { status: 401 }),
      ),
    )
    const { router, wrapper } = await mountLogin()

    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('Wrong username or password')
    expect((wrapper.get('input[name="username"]').element as HTMLInputElement).value).toBe('erin')
    expect((wrapper.get('input[name="password"]').element as HTMLInputElement).value).toBe('')
    expect(wrapper.get('input[name="password"]').attributes('disabled')).toBeUndefined()
    expect(router.currentRoute.value.name).toBe('login')
  })

  it('shows a network error when the server cannot be reached', async () => {
    stubLogin(() => Promise.reject(new TypeError('offline')))
    const { wrapper } = await mountLogin()

    await fill(wrapper)
    await wrapper.get('form').trigger('submit')
    await flushPromises()

    expect(wrapper.get('[role="alert"]').text()).toContain('Could not reach the server')
  })
})
