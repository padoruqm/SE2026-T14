import { ApiError } from '@/shared/http'

/** The form field a failure belongs to, so the form can point at it. */
export type AnnotationField = 'title' | 'note' | 'attributes' | 'position'

const FIELD_LABELS: Record<AnnotationField, string> = {
  title: 'title',
  note: 'note',
  attributes: 'attributes',
  position: 'position',
}

interface FieldProblem {
  field: AnnotationField | null
  name: string | null
  reason: string | null
}

function firstFieldProblem(error: ApiError): FieldProblem | null {
  const fields = error.details.fields
  if (!Array.isArray(fields) || fields.length === 0) return null
  const entry: unknown = fields[0]
  if (typeof entry !== 'object' || entry === null) return null
  const location =
    'location' in entry && Array.isArray(entry.location) ? entry.location.map(String) : []
  const reason = 'reason' in entry && typeof entry.reason === 'string' ? entry.reason : null
  const parts = location[0] === 'body' ? location.slice(1) : location
  const [head, key] = parts
  let field: AnnotationField | null = null
  if (head === 'title' || head === 'note' || head === 'attributes') field = head
  else if (head && ['lon', 'lat', 'x', 'y', 'z', 'crs'].includes(head)) field = 'position'
  const name = field === 'attributes' && key ? `attribute “${key}”` : field && FIELD_LABELS[field]
  return { field, name: name ?? head ?? null, reason }
}

/** Which field of the form a server refusal is about, if any. */
export function annotationErrorField(error: unknown): AnnotationField | null {
  if (!(error instanceof ApiError) || error.status !== 422) return null
  return firstFieldProblem(error)?.field ?? null
}

/** Turns any failure of an annotation call into a sentence for the person using the page. */
export function describeAnnotationError(error: unknown): string {
  if (!(error instanceof ApiError)) return 'Something went wrong. Please try again.'
  if (error.status === 0) return 'Could not reach the server. Check your connection and retry.'
  if (error.status === 401) return 'Your session has expired. Sign in again and retry.'
  if (error.status === 409 && error.code === 'CRS_REQUIRED') {
    return 'This project has no coordinate system yet: upload a tile first.'
  }
  if (error.status === 409 && error.code === 'LOCKED') {
    return error.heldBy
      ? `The project is locked by ${error.heldBy}. You can look, but not change annotations until they leave.`
      : 'You no longer hold the project lock (it may have expired). Reopen the project to make changes.'
  }
  if (error.code === 'NOT_LOCK_HOLDER') {
    return 'You no longer hold the project lock, so changes are not allowed.'
  }
  if (error.status === 403) return 'Your account can view annotations but not change them.'
  if (error.status === 404) {
    return 'This annotation or its project no longer exists. Reload the page to see the current list.'
  }
  if (error.status === 422) {
    const problem = firstFieldProblem(error)
    if (problem?.name) {
      const cleaned = problem.reason?.replace(/^Value error, /, '').replace(/\.$/, '')
      const reason = cleaned ? `: ${cleaned}` : ''
      return `The server did not accept the ${problem.name}${reason}.`
    }
    return error.message
  }
  if (error.status >= 500) return 'The server had a problem. Please try again in a moment.'
  return error.message
}
