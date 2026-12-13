import { describeApiError } from '@/shared/apiErrors'

import { formatBytes } from './format'

export class MapApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: unknown = null,
  ) {
    super(message)
  }

  get retryable(): boolean {
    return this.status === 0 || this.status >= 500
  }
}

export function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError'
}

export function networkError(): MapApiError {
  return new MapApiError(0, 'NETWORK', 'Could not reach the server.')
}

/** Builds an error from the `{"error":{code,message,details}}` body the API uses. */
export function errorFromResponse(status: number, body: unknown): MapApiError {
  const info =
    typeof body === 'object' && body !== null && 'error' in body && typeof body.error === 'object'
      ? (body.error as { code?: unknown; message?: unknown; details?: unknown } | null)
      : null
  return new MapApiError(
    status,
    typeof info?.code === 'string' ? info.code : `HTTP_${status}`,
    typeof info?.message === 'string' ? info.message : `Request failed (${status}).`,
    info?.details ?? null,
  )
}

function heldBy(details: unknown): string | null {
  if (typeof details === 'object' && details !== null && 'heldBy' in details) {
    const holder = details.heldBy
    if (typeof holder === 'string') return holder
    if (typeof holder === 'object' && holder !== null && 'username' in holder) {
      return typeof holder.username === 'string' ? holder.username : null
    }
  }
  return null
}

export interface ErrorContext {
  maxUploadBytes?: number | null
  /** What failed: a tile upload (the default), a site write, or loading the map. */
  subject?: 'tile' | 'site' | 'project'
}

/** Turns any failure into text for the person using the page. */
export function describeMapError(error: unknown, context: ErrorContext = {}): string {
  if (!(error instanceof MapApiError)) return 'Something went wrong. Please try again.'
  if (context.subject === 'site' || context.subject === 'project') {
    return describeApiError(error, { subject: context.subject })
  }
  if (error.status === 0) return 'Could not reach the server. Check your connection and retry.'
  if (error.status === 401) return 'Your session has expired. Sign in again and retry.'
  if (error.status === 413) {
    const limit = context.maxUploadBytes ? ` of ${formatBytes(context.maxUploadBytes)}` : ''
    return `The file is larger than the upload limit${limit}.`
  }
  if (error.status === 415) return 'Only .las and .laz files can be added.'
  if (error.status === 422 && error.code === 'CRS_REQUIRED') {
    return 'This file does not say which coordinate system it uses, so it cannot be placed on the map. Assign one (an EPSG code) in your point cloud software and upload it again.'
  }
  if (error.status === 422 && error.code === 'INVALID_POINT_CLOUD') {
    return 'This file is not a readable LAS or LAZ point cloud. It may be damaged or cut short.'
  }
  if (error.status === 409 && error.code === 'CONFLICT') {
    return 'This tile is already in the project (same name and size), so it was not added again.'
  }
  if (error.status === 409 && error.code === 'LOCKED') {
    const holder = heldBy(error.details)
    return `The project is locked${holder ? ` by ${holder}` : ' by another editor'}. You can look, but not change anything until they leave.`
  }
  if (error.status === 403 || error.code === 'NOT_LOCK_HOLDER') {
    return error.code === 'NOT_LOCK_HOLDER'
      ? 'You no longer hold the project lock, so changes are not allowed.'
      : 'Your account is not allowed to make changes.'
  }
  if (error.status === 404) return 'This project no longer exists.'
  if (error.status === 422) return error.message
  if (error.status >= 500) return 'The server had a problem. Please try again in a moment.'
  return error.message
}
