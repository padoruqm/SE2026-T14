import { apiFetch } from '@/shared/http'

export type AccountRole = 'admin' | 'editor' | 'viewer'

export interface Account {
  id: string
  username: string
  role: AccountRole
  disabled: boolean
  createdAt: string
  lastSeenAt: string | null
  online: boolean
  sessions: number
  editing: string | null
  contributions: number
}

export interface ServerInfo {
  cpuCount: number
  load: number[]
  memoryTotalBytes: number | null
  memoryAvailableBytes: number | null
  processMemoryBytes: number | null
  uptimeSeconds: number
  disk: { totalBytes: number; usedBytes: number; freeBytes: number }
  storage: { name: string; projectId: string | null; bytes: number }[]
  jobs: { id: string; type: string; target: string; state: string; progress: number | null }[]
}

export interface AuditEntry {
  id: number
  at: string
  actor: string | null
  actingAs: string | null
  action: string
  targetType: string | null
  targetId: string | null
  targetName: string | null
  projectId: string | null
  /** The project the target is in (its last known name once deleted). */
  projectName?: string | null
  status: number
  detail: string | null
}

export interface Asset {
  kind: 'tile' | 'site' | 'export' | 'point cloud' | 'other'
  id: string
  name: string
  projectId: string | null
  projectName: string | null
  sizeBytes: number
  files: number
  /** Site status, export format, or `missing` / `unreferenced`. */
  status: string | null
  detail: string | null
  createdBy: string | null
  createdAt: string | null
  /** Where the app shows it. */
  link: string | null
}

export const listAssets = () => apiFetch<Asset[]>('/api/admin/assets')

const users = '/api/admin/users'

export const listAccounts = () => apiFetch<Account[]>(users)
export const createAccount = (body: { username: string; role: AccountRole; password: string }) =>
  apiFetch<Account>(users, { method: 'POST', body })
export const updateAccount = (
  id: string,
  body: { role?: AccountRole; disabled?: boolean; password?: string },
) => apiFetch<Account>(`${users}/${encodeURIComponent(id)}`, { method: 'PATCH', body })
export const deleteAccount = (id: string) =>
  apiFetch<void>(`${users}/${encodeURIComponent(id)}`, { method: 'DELETE' })
export const endSessions = (id: string) =>
  apiFetch<void>(`${users}/${encodeURIComponent(id)}/sessions`, { method: 'DELETE' })
export const actAs = (username: string) =>
  apiFetch<void>('/api/admin/impersonate', { method: 'POST', body: { username } })
export const stopActing = () => apiFetch<void>('/api/admin/impersonate', { method: 'DELETE' })
export const serverInfo = () => apiFetch<ServerInfo>('/api/admin/server')
export function auditLog(filter: { user?: string; q?: string; failed?: boolean }) {
  const params = new URLSearchParams({ limit: '300' })
  if (filter.user) params.set('user', filter.user)
  if (filter.q) params.set('q', filter.q)
  if (filter.failed) params.set('failed', 'true')
  return apiFetch<AuditEntry[]>(`/api/admin/audit?${params}`)
}
