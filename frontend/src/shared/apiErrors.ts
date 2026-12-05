// Plain-language texts for failed calls to the sites, build, recipe and exports routes.
// Works on any error shaped like `ApiError` (shared/http) or `MapApiError` (features/map):
// a status (0 when the server was not reached), a stable code, the server message and details.

export interface ApiErrorLike {
  status: number
  code: string
  message: string
  details: unknown
}

/** What the person was working on, so a 404 or a 422 can name it. */
export type ErrorSubject = 'site' | 'export' | 'recipe' | 'project' | 'build'

export interface DescribeOptions {
  subject?: ErrorSubject
  /** Text when nothing more specific is known. */
  fallback?: string
}

const NETWORK = 'Could not reach the server. Check your connection and try again.'
const SERVER = 'The server had a problem. Please try again in a moment.'
const FALLBACK = 'Something went wrong. Please try again.'

// Default messages of the server's error classes: they say nothing a person can act on.
const GENERIC_SERVER_MESSAGES = new Set([
  'The request is invalid',
  'The request conflicts with the current state of the resource',
  'An unexpected error occurred',
])

const NOT_FOUND: Record<ErrorSubject, string> = {
  site: 'This site no longer exists. Another editor may have deleted it; reload the page.',
  export: 'This export no longer exists, or it was hidden by an editor.',
  recipe: 'This site no longer exists, so its recipe cannot be saved.',
  project: 'This project no longer exists.',
  build: 'This site no longer exists, so it cannot be built.',
}

export function isApiErrorLike(error: unknown): error is ApiErrorLike {
  if (typeof error !== 'object' || error === null) return false
  const candidate = error as Partial<ApiErrorLike>
  return typeof candidate.status === 'number' && typeof candidate.code === 'string'
}

export function heldByOf(details: unknown): string | null {
  if (typeof details !== 'object' || details === null || !('heldBy' in details)) return null
  const holder = (details as { heldBy: unknown }).heldBy
  if (typeof holder === 'string') return holder
  if (typeof holder === 'object' && holder !== null && 'username' in holder) {
    const name = (holder as { username: unknown }).username
    return typeof name === 'string' ? name : null
  }
  return null
}

export interface FieldProblem {
  location: string[]
  reason: string
}

/** The first `details.fields` entry of a 422 VALIDATION_ERROR, if any. */
export function firstField(details: unknown): FieldProblem | null {
  if (typeof details !== 'object' || details === null || !('fields' in details)) return null
  const fields = (details as { fields: unknown }).fields
  if (!Array.isArray(fields) || fields.length === 0) return null
  const [first] = fields as unknown[]
  if (typeof first !== 'object' || first === null) return null
  const { location, reason } = first as { location?: unknown; reason?: unknown }
  return {
    location: Array.isArray(location) ? location.map(String) : [],
    reason: typeof reason === 'string' ? reason : '',
  }
}

const sentence = (text: string) => {
  const trimmed = text.trim()
  if (!trimmed) return trimmed
  const capital = trimmed[0]!.toUpperCase() + trimmed.slice(1)
  return /[.!?]$/.test(capital) ? capital : `${capital}.`
}

function describeValidation(error: ApiErrorLike, subject: ErrorSubject | undefined): string {
  const field = firstField(error.details)
  const where = field?.location ?? []
  const reason = field?.reason ?? ''
  const last = where[where.length - 1]

  if (where.includes('name') || last === 'name') {
    return 'A site name needs 1 to 80 characters.'
  }
  if (/does not overlap any tile/i.test(reason)) {
    const layer = /survey layer (.+)$/.exec(reason)?.[1]
    return `The rectangle does not cover any tile of the ${layer ? `survey ${layer}` : 'active survey'}. Draw it over the tiles of the active survey (the amber outline).`
  }
  if (/Upload tiles before drawing a site/i.test(reason)) {
    return 'Upload tiles before drawing a site.'
  }
  if (/no such layer/i.test(reason)) {
    return 'The survey this site was drawn on no longer exists. Reload the map and draw it again.'
  }
  if (where.includes('polygon') && !where.includes('recipe')) {
    if (/intersect itself/i.test(reason)) return 'The site outline crosses itself. Draw it again.'
    if (/no area/i.test(reason)) return 'The site outline has no area. Draw a larger rectangle.'
    return reason
      ? `The site outline was refused: ${sentence(reason)}`
      : 'The site outline was refused.'
  }
  if (where.includes('recipe') || subject === 'recipe') {
    const opsAt = where.indexOf('ops')
    const step = opsAt >= 0 && where[opsAt + 1] !== undefined ? Number(where[opsAt + 1]) + 1 : null
    const prefix = step !== null && Number.isFinite(step) ? `Step ${step}: ` : ''
    return `The server refused the recipe. ${prefix}${sentence(reason || 'It is not valid')}`
  }
  if (where.includes('format')) return 'Choose LAZ or LAS.'
  if (where.includes('note')) return 'The note can be at most 1000 characters.'
  if (reason) return sentence(reason)
  return GENERIC_SERVER_MESSAGES.has(error.message)
    ? 'The request was not valid.'
    : sentence(error.message)
}

function describeConflict(error: ApiErrorLike, subject: ErrorSubject | undefined): string {
  const message = error.message
  if (/already exists/i.test(message)) {
    const name = /A site named (.+) already exists/.exec(message)?.[1]
    return name
      ? `A site named “${name}” already exists in this project. Choose another name.`
      : 'That name is already used by another site of this project. Choose another name.'
  }
  if (/building or exporting/i.test(message)) {
    return 'This site is building or exporting right now. Wait until it finishes, then try again.'
  }
  if (/already running/i.test(message)) {
    return 'A build or export of this site is already running. Wait until it finishes.'
  }
  if (/Rebuild the site before exporting/i.test(message)) {
    return 'Rebuild the site first: only a site whose 3D data matches its recipe can be exported.'
  }
  if (/does not overlap any tile|has no tiles any more/i.test(message)) {
    return 'No tile of this site’s survey covers it any more, so it cannot be built.'
  }
  if (!GENERIC_SERVER_MESSAGES.has(message) && message) return sentence(message)
  return subject === 'site' || subject === 'build'
    ? 'The site changed meanwhile. Reload the page and try again.'
    : 'This conflicts with a change made meanwhile. Reload the page and try again.'
}

/** One sentence (or two) a person can act on, for any failed call. */
export function describeApiError(error: unknown, options: DescribeOptions = {}): string {
  const { subject, fallback = FALLBACK } = options
  if (!isApiErrorLike(error)) return fallback
  const { status, code } = error
  if (status === 0) return NETWORK
  if (status === 401) return 'Your session has expired. Sign in again and retry.'
  if (code === 'LOCKED') {
    const holder = heldByOf(error.details)
    return holder
      ? `${holder} is editing this project, so changes are not allowed until they leave.`
      : 'You do not hold this project’s lock any more. Reopen the project from the Projects page and try again.'
  }
  if (code === 'NOT_LOCK_HOLDER') {
    return 'You no longer hold the project lock, so changes are not allowed.'
  }
  if (status === 403) return 'Your account can look but not change anything.'
  if (status === 404) return subject ? NOT_FOUND[subject] : 'This item no longer exists.'
  if (status === 410) return 'The file is no longer on the server.'
  if (status === 409) return describeConflict(error, subject)
  if (status === 422) return describeValidation(error, subject)
  if (status >= 500) return SERVER
  return error.message && !GENERIC_SERVER_MESSAGES.has(error.message)
    ? sentence(error.message)
    : fallback
}

/** A site's `error` after a failed build, in words. */
export function describeBuildFailure(error: string | null): string {
  if (!error) return 'The last build of this site failed. Rebuild to try again.'
  if (error === 'interrupted') {
    return 'The server restarted while this site was building, so the build stopped. Rebuild to try again.'
  }
  if (/keep no points/i.test(error)) {
    return 'The site and its recipe keep no points. Loosen the class filter or the cuts in the recipe, then rebuild.'
  }
  if (/tile file .* missing/i.test(error)) {
    return 'A tile file of this site is missing on the server. Upload the tiles again, then rebuild.'
  }
  return `The last build failed: ${sentence(error)} Rebuild to try again.`
}
