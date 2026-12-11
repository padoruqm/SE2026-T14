import { apiFetch } from '@/shared/http'

export type ProjectStatus = 'draft' | 'active' | 'paused'

export interface ProjectLock {
  heldBy: string
  expiresAt: string
}

/** One survey layer of a project (SPEC section 4, "Tile layers"). */
export interface ProjectLayer {
  id: string
  label: string
  tileCount: number
  crs: string | null
  pointCount?: number
  areaKm2?: number
}

export interface Project {
  id: string
  name: string
  crs: string | null
  status: ProjectStatus
  tileCount: number
  siteCount: number
  updatedAt: string
  createdBy: string
  lock: ProjectLock | null
  /** Survey layers; older answers may omit them. */
  layers?: ProjectLayer[]
}

const projectPath = (id: string) => `/api/projects/${encodeURIComponent(id)}`

export function listProjects(signal?: AbortSignal): Promise<Project[]> {
  return apiFetch<Project[]>('/api/projects', { signal })
}

export function createProject(name: string): Promise<Project> {
  return apiFetch<Project>('/api/projects', { method: 'POST', body: { name } })
}

export function getProject(id: string, signal?: AbortSignal): Promise<Project> {
  return apiFetch<Project>(projectPath(id), { signal })
}

export function updateProject(
  id: string,
  patch: { name?: string; status?: ProjectStatus },
): Promise<Project> {
  return apiFetch<Project>(projectPath(id), { method: 'PATCH', body: patch })
}

export function deleteProject(id: string): Promise<void> {
  return apiFetch(projectPath(id), { method: 'DELETE' })
}

/**
 * Run a change that needs the project lock: with the lock already held (the project being
 * edited), or taking it just for the change.
 */
export async function withLock<T>(id: string, held: boolean, run: () => Promise<T>): Promise<T> {
  if (held) return run()
  await acquireLock(id)
  try {
    return await run()
  } finally {
    await releaseLock(id).catch(() => {})
  }
}

export function acquireLock(id: string): Promise<ProjectLock> {
  return apiFetch<ProjectLock>(`${projectPath(id)}/lock`, { method: 'POST' })
}

export function heartbeatLock(id: string): Promise<ProjectLock> {
  return apiFetch<ProjectLock>(`${projectPath(id)}/lock/heartbeat`, { method: 'POST' })
}

export function releaseLock(id: string, options: { keepalive?: boolean } = {}): Promise<void> {
  return apiFetch(`${projectPath(id)}/lock`, {
    method: 'DELETE',
    keepalive: options.keepalive,
    redirectOnUnauthorized: false,
  })
}
