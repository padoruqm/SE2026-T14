import type { Annotation, AnnotationAttributes, AttributeValue } from './api'

export const TITLE_MAX = 120
export const NOTE_MAX = 2000
export const ATTRIBUTE_KEY_MAX = 64
export const ATTRIBUTE_VALUE_MAX = 500
export const ATTRIBUTES_MAX = 32

export interface AttributeRow {
  key: string
  value: string
  /** The value the server sent, kept as is (number, boolean, null) while its text is unchanged. */
  original?: AttributeValue
}

export interface AnnotationDraft {
  title: string
  note: string
  attributes: AttributeRow[]
}

export interface DraftErrors {
  title?: string
  note?: string
  attributes?: string
  /** Problems of single attribute rows, by row index. */
  rows: Record<number, string>
}

export interface DraftValues {
  title: string
  note: string | null
  attributes: AnnotationAttributes | null
}

export function formatAttributeValue(value: AttributeValue | undefined): string {
  if (value === null || value === undefined) return ''
  return String(value)
}

export function emptyDraft(): AnnotationDraft {
  return { title: '', note: '', attributes: [] }
}

export function draftFrom(annotation: Annotation): AnnotationDraft {
  return {
    title: annotation.title,
    note: annotation.note,
    attributes: Object.entries(annotation.attributes).map(([key, value]) => ({
      key,
      value: formatAttributeValue(value),
      original: value,
    })),
  }
}

const isBlankRow = (row: AttributeRow) => !row.key.trim() && !row.value.trim()

/**
 * Checks a draft against the limits the server applies and builds the values to send.
 * Rows with neither a name nor a value are ignored; an empty note or attribute list is null.
 */
export function validateDraft(draft: AnnotationDraft): {
  errors: DraftErrors
  values: DraftValues | null
} {
  const errors: DraftErrors = { rows: {} }
  const title = draft.title.trim()
  if (!title) errors.title = 'Enter a title.'
  else if (title.length > TITLE_MAX) {
    errors.title = `Keep the title to ${TITLE_MAX} characters or fewer.`
  }
  if (draft.note.length > NOTE_MAX) {
    errors.note = `Keep the note to ${NOTE_MAX} characters or fewer.`
  }

  const attributes: AnnotationAttributes = {}
  const seen = new Set<string>()
  let count = 0
  draft.attributes.forEach((row, index) => {
    if (isBlankRow(row)) return
    count += 1
    const key = row.key.trim()
    if (!key) errors.rows[index] = 'Give this value a name.'
    else if (key.length > ATTRIBUTE_KEY_MAX) {
      errors.rows[index] = `Keep the name to ${ATTRIBUTE_KEY_MAX} characters or fewer.`
    } else if (seen.has(key)) errors.rows[index] = `“${key}” is used twice.`
    else if (row.value.length > ATTRIBUTE_VALUE_MAX) {
      errors.rows[index] = `Keep the value to ${ATTRIBUTE_VALUE_MAX} characters or fewer.`
    }
    seen.add(key)
    const unchanged = row.original !== undefined && formatAttributeValue(row.original) === row.value
    attributes[key] = unchanged ? (row.original as AttributeValue) : row.value
  })
  if (count > ATTRIBUTES_MAX) errors.attributes = `At most ${ATTRIBUTES_MAX} attributes.`

  const valid =
    !errors.title && !errors.note && !errors.attributes && Object.keys(errors.rows).length === 0
  return {
    errors,
    values: valid
      ? {
          title,
          note: draft.note.trim() ? draft.note : null,
          attributes: count ? attributes : null,
        }
      : null,
  }
}
