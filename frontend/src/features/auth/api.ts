import { apiFetch } from '@/shared/http'

export type Role = 'admin' | 'editor' | 'viewer'

export interface User {
  id: string
  username: string
  role: Role
  /** The admin acting as this user, while they do. */
  impersonator?: { username: string } | null
}

interface Session {
  user: User
}

export async function login(username: string, password: string): Promise<User> {
  const session = await apiFetch<Session>('/api/auth/login', {
    method: 'POST',
    body: { username, password },
    redirectOnUnauthorized: false,
  })
  return session.user
}

export async function logout(): Promise<void> {
  await apiFetch('/api/auth/logout', { method: 'POST', redirectOnUnauthorized: false })
}

export async function changePassword(current: string, next: string): Promise<void> {
  await apiFetch('/api/auth/password', { method: 'POST', body: { current, new: next } })
}

export async function fetchCurrentUser(): Promise<User> {
  const session = await apiFetch<Session>('/api/auth/me', { redirectOnUnauthorized: false })
  return session.user
}
