import { computed, ref } from 'vue'

import { ApiError } from '@/shared/http'

import * as authApi from './api'
import type { User } from './api'

const user = ref<User | null>(null)
const loaded = ref(false)
let loading: Promise<void> | null = null

function clear(): void {
  user.value = null
  loaded.value = true
}

/** Ask the server who is signed in. Runs once; later calls reuse the answer. */
function loadUser(): Promise<void> {
  if (loaded.value) return Promise.resolve()
  loading ??= (async () => {
    try {
      user.value = await authApi.fetchCurrentUser()
      loaded.value = true
    } catch (caught) {
      user.value = null
      // Only a clear "no session" is final; an unreachable server is asked again later.
      loaded.value = caught instanceof ApiError && caught.status === 401
    } finally {
      loading = null
    }
  })()
  return loading
}

async function login(username: string, password: string): Promise<void> {
  user.value = await authApi.login(username, password)
  loaded.value = true
}

async function logout(): Promise<void> {
  try {
    await authApi.logout()
  } catch (caught) {
    if (!(caught instanceof ApiError && caught.status === 401)) throw caught
  }
  clear()
}

/** Forget the user without calling the server, for example after a 401 from any request. */
function expireSession(): void {
  clear()
}

export function resetAuth(): void {
  user.value = null
  loaded.value = false
  loading = null
}

export function useAuth() {
  return {
    user,
    loaded,
    // Admins have every editor right.
    isEditor: computed(() => user.value?.role === 'editor' || user.value?.role === 'admin'),
    /** The person is an admin (also while acting as someone else). */
    isAdmin: computed(() => user.value?.role === 'admin' || !!user.value?.impersonator),
    impersonator: computed(() => user.value?.impersonator ?? null),
    loadUser,
    login,
    logout,
    expireSession,
  }
}
