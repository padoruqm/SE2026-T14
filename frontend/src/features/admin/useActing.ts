import { useRouter } from 'vue-router'

import { resetAuth, useAuth } from '@/features/auth/useAuth'
import { editingProject } from '@/features/projects/editing'

import { actAs, stopActing } from './api'

/** Start and stop acting as another account (admins), then reload who the page is for. */
export function useActing() {
  const router = useRouter()
  const auth = useAuth()
  async function reloadUser(): Promise<void> {
    // A project lock belongs to whoever took it; the new identity starts without one.
    editingProject.value = null
    resetAuth()
    await auth.loadUser()
  }
  async function start(username: string): Promise<void> {
    await actAs(username)
    await reloadUser()
    await router.push('/')
  }
  async function stop(): Promise<void> {
    await stopActing()
    await reloadUser()
    await router.push('/admin')
  }
  return { start, stop }
}
