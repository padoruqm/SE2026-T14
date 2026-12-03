import type { RouteLocationNormalized, RouteLocationRaw, Router } from 'vue-router'

import { setUnauthorizedHandler } from '@/shared/http'

import { useAuth } from './useAuth'

export const HOME_PATH = '/'

/** Only same-site paths are followed after login, so `next` cannot send anyone elsewhere. */
export function safeNext(next: unknown): string {
  if (typeof next !== 'string' || !next.startsWith('/') || next.startsWith('//')) return HOME_PATH
  if (next.startsWith('/login')) return HOME_PATH
  return next
}

export async function authGuard(to: RouteLocationNormalized): Promise<true | RouteLocationRaw> {
  const auth = useAuth()
  await auth.loadUser()
  if (to.meta.public) {
    return auth.user.value ? safeNext(to.query.next) : true
  }
  if (auth.user.value) return true
  return { name: 'login', query: { next: to.fullPath } }
}

/** Guard every route but the public ones, and send a 401 from any call to the login page. */
export function installAuth(router: Router): void {
  router.beforeEach(authGuard)
  setUnauthorizedHandler(() => {
    useAuth().expireSession()
    const current = router.currentRoute.value
    if (current.meta.public) return
    void router.replace({ name: 'login', query: { next: current.fullPath, ended: '1' } })
  })
  // A sign-in elsewhere ends this session: the presence reports (every 20 s) meet the 401.
}
