import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { installAuth, LoginPage } from '@/features/auth'

export const routes: RouteRecordRaw[] = [
  // The app is two pages: this map and the 3D view of a site. The old pages now open the map
  // with the matching focus, so their links keep working.
  { path: '/', name: 'map', component: () => import('@/features/home/MapHome.vue') },
  { path: '/login', name: 'login', component: LoginPage, meta: { public: true } },
  {
    path: '/projects/:id/sites/:siteId',
    name: 'site-editor',
    component: () => import('@/features/editor/EditorPage.vue'),
    props: true,
  },
  { path: '/projects', redirect: '/' },
  { path: '/upload', redirect: { path: '/', query: { tab: 'inspect' } } },
  {
    path: '/projects/:id/map',
    redirect: (to) => ({ path: '/', query: { project: to.params.id as string } }),
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export function createAppRouter(history = createWebHistory()) {
  const router = createRouter({ history, routes })
  installAuth(router)
  return router
}

export const router = createAppRouter()
