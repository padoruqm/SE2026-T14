import { computed, onScopeDispose, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'

import { useAuth } from '@/features/auth/useAuth'
import { apiFetch } from '@/shared/http'

export interface Place {
  view: 'map' | '3d' | 'other'
  projectId: string | null
  projectName: string | null
  siteId: string | null
  siteName: string | null
}

export interface Editing {
  projectId: string
  projectName: string
  since: string
}

export interface Person {
  username: string
  role: 'admin' | 'editor' | 'viewer'
  online: boolean
  lastSeenAt: string | null
  place: Place | null
  /** The lock taken last; `editingProjects` has every lock the person holds. */
  editing: Editing | null
  editingProjects?: Editing[]
}

/** The person's lock of this project, if they hold it (one person can hold several). */
export function editingIn(person: Person, projectId: string | null | undefined): Editing | null {
  if (!projectId) return null
  const all = person.editingProjects ?? (person.editing ? [person.editing] : [])
  return all.find((lock) => lock.projectId === projectId) ?? null
}

const REPORT_MS = 20_000

// One list for the whole page: the header, the map and the 3D view read it.
const people = shallowRef<Person[]>([])
let started = false

async function refresh(): Promise<void> {
  try {
    people.value = await apiFetch<Person[]>('/api/presence')
  } catch {
    // Kept as it was; the next round tries again (a 401 goes to the login page).
  }
}

/**
 * Report where this page is (map or 3D, which project and site) every 20 s and on every move,
 * and keep the people list fresh. Called once, by the app shell.
 */
export function startPresence(): void {
  if (started) return
  started = true
  const route = useRoute()
  const auth = useAuth()
  const place = computed(() => {
    const params = route.params as Record<string, string | undefined>
    if (route.name === 'site-editor')
      return { view: '3d' as const, projectId: params.id ?? null, siteId: params.siteId ?? null }
    if (route.name === 'map') {
      const project = typeof route.query.project === 'string' ? route.query.project : null
      return { view: 'map' as const, projectId: project, siteId: null }
    }
    return { view: 'other' as const, projectId: null, siteId: null }
  })
  async function report(): Promise<void> {
    if (!auth.user.value || document.hidden) return
    await apiFetch('/api/presence', { method: 'POST', body: place.value }).catch(() => {})
    await refresh()
  }
  watch(place, () => void report(), { deep: true })
  watch(
    () => auth.user.value?.username,
    (name) => {
      if (name) void report()
      else people.value = []
    },
    { immediate: true },
  )
  const timer = setInterval(() => void report(), REPORT_MS)
  const onVisible = () => document.hidden || void report()
  document.addEventListener('visibilitychange', onVisible)
  onScopeDispose(() => {
    clearInterval(timer)
    document.removeEventListener('visibilitychange', onVisible)
    started = false
  })
}

/** The people list, and the others (not me) who are in a project right now. */
export function usePeople() {
  const auth = useAuth()
  const others = computed(() =>
    people.value.filter((person) => person.username !== auth.user.value?.username),
  )
  const inProject = (projectId: string | null | undefined) =>
    others.value.filter(
      (person) =>
        person.online &&
        projectId &&
        (person.place?.projectId === projectId || !!editingIn(person, projectId)),
    )
  return { people, others, inProject, refresh }
}

/** "now", "3 min ago", "yesterday", or a date: how long ago `iso` was. */
export function ago(iso: string | null): string {
  if (!iso) return 'never'
  const seconds = (Date.now() - new Date(iso).getTime()) / 1000
  if (seconds < 90) return 'just now'
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`
  if (seconds < 86_400) return `${Math.round(seconds / 3600)} h ago`
  if (seconds < 172_800) return 'yesterday'
  return new Date(iso).toLocaleDateString(undefined, { dateStyle: 'medium' })
}

/** What a person is doing, in a few words. */
export function doing(person: Person): string {
  if (!person.online)
    return person.lastSeenAt
      ? `Last seen ${ago(person.lastSeenAt)}`
      : 'Not seen since people tracking began'
  const place = person.place
  const where =
    place?.view === '3d' && place.siteName
      ? `in 3D: ${place.siteName}${place.projectName ? ` (${place.projectName})` : ''}`
      : place?.view === 'map' && place.projectName
        ? `on the map: ${place.projectName}`
        : place?.view === 'map'
          ? 'on the map'
          : 'online'
  const locks = person.editingProjects ?? (person.editing ? [person.editing] : [])
  if (locks.length) return `Editing ${locks.map((lock) => lock.projectName).join(', ')} · ${where}`
  return where === 'online' ? 'Online' : `Looking ${where}`
}
