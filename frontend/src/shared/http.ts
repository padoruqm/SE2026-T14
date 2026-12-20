/** A failed API call: the HTTP status (0 when the server was not reached) and the stable error code. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: Record<string, unknown> = {},
  ) {
    super(message)
  }

  /** The editor who holds the project lock, when the server says so. */
  get heldBy(): string | null {
    return typeof this.details.heldBy === 'string' ? this.details.heldBy : null
  }
}

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  body?: unknown
  signal?: AbortSignal
  /** Lets the request finish while the page is being closed. */
  keepalive?: boolean
  /** Send the person to the login page on a 401. Off for calls where 401 is an expected answer. */
  redirectOnUnauthorized?: boolean
}

const NETWORK_MESSAGE = 'Could not reach the server. Check your connection and try again.'

let unauthorizedHandler: (() => void) | null = null

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

export function notifyUnauthorized(): void {
  unauthorizedHandler?.()
}

async function readError(response: Response): Promise<ApiError> {
  let code = 'UNEXPECTED'
  let message = `The server answered ${response.status}.`
  let details: Record<string, unknown> = {}
  try {
    const body: unknown = await response.json()
    const error = typeof body === 'object' && body !== null && 'error' in body ? body.error : null
    if (typeof error === 'object' && error !== null) {
      if ('code' in error && typeof error.code === 'string') code = error.code
      if ('message' in error && typeof error.message === 'string') message = error.message
      if ('details' in error && typeof error.details === 'object' && error.details !== null) {
        details = error.details as Record<string, unknown>
      }
    }
  } catch {
    // The body is not JSON: keep the generic message.
  }
  return new ApiError(response.status, code, message, details)
}

/** Same-origin JSON call. Cookies travel with it; failures throw an `ApiError`. */
export async function apiFetch<T = void>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, signal, keepalive, redirectOnUnauthorized = true } = options
  let response: Response
  try {
    response = await fetch(path, {
      method,
      credentials: 'same-origin',
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
      keepalive,
    })
  } catch (caught) {
    if (signal?.aborted) throw caught
    throw new ApiError(0, 'NETWORK_ERROR', NETWORK_MESSAGE)
  }
  if (!response.ok) {
    const error = await readError(response)
    if (response.status === 401 && redirectOnUnauthorized) notifyUnauthorized()
    throw error
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}
