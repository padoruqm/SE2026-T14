import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { installAuth, LoginPage } from '@/features/auth'
import { UploadPage } from '@/features/upload'
import ViewerPage from '@/features/viewer/ViewerPage.vue'

export const routes: RouteRecordRaw[] = [
  { path: '/', name: 'map', component: () => import('@/features/home/MapHome.vue') },
  { path: '/login', name: 'login', component: LoginPage, meta: { public: true } },
  { path: '/upload', name: 'upload', component: UploadPage },
  { path: '/viewer/:id', name: 'viewer', component: ViewerPage, props: true },
]

export function createAppRouter(history = createWebHistory()) {
  const router = createRouter({ history, routes })
  installAuth(router)
  return router
}

export const router = createAppRouter()
