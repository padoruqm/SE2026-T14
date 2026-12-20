import type { Annotation } from './api'
import { formatAttributeValue } from './form'

/** Lower case without accents, so "kiama" finds "Kiamá". */
export function fold(text: string): string {
  return text
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase()
}

function haystack(annotation: Annotation): string {
  return fold(
    [
      annotation.title,
      annotation.note,
      annotation.createdBy,
      annotation.siteId ?? '',
      ...Object.entries(annotation.attributes).flatMap(([key, value]) => [
        key,
        formatAttributeValue(value),
      ]),
    ].join('\n'),
  )
}

/**
 * The annotations whose title, note, author, site or attributes contain every word of the query
 * (case and accents ignored). An empty query keeps them all.
 */
export function filterAnnotations(annotations: readonly Annotation[], query: string): Annotation[] {
  const words = fold(query).split(/\s+/).filter(Boolean)
  if (words.length === 0) return [...annotations]
  return annotations.filter((annotation) => {
    const text = haystack(annotation)
    return words.every((word) => text.includes(word))
  })
}

export type KindFilter = 'all' | Annotation['kind']

/** The annotations of one kind (point, line, polygon), or all of them. */
export function filterByKind(annotations: readonly Annotation[], kind: KindFilter): Annotation[] {
  return kind === 'all' ? [...annotations] : annotations.filter((item) => item.kind === kind)
}

/** How many annotations of each kind, for the filter buttons. */
export function kindCounts(annotations: readonly Annotation[]): Record<KindFilter, number> {
  const counts: Record<KindFilter, number> = {
    all: annotations.length,
    point: 0,
    line: 0,
    polygon: 0,
  }
  for (const annotation of annotations) counts[annotation.kind] += 1
  return counts
}
