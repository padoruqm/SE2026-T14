import type {
  Annotation,
  AnnotationAttributes,
  AnnotationCreate,
  AnnotationKind,
  AnnotationMeasurements,
  AnnotationUpdate,
  SegmentMeasurement,
} from '@/api/generated'
import { ApiError, apiFetch } from '@/shared/http'

export type {
  Annotation,
  AnnotationAttributes,
  AnnotationCreate,
  AnnotationKind,
  AnnotationMeasurements,
  AnnotationUpdate,
  SegmentMeasurement,
}
export type AttributeValue = AnnotationAttributes[string]

/** The attribute that marks an annotation saved from the Measure tool (its mode). */
export const MEASURE_ATTRIBUTE = 'measure'
/** Yellow: measurements must not look like the pink annotation pins. */
export const MEASURE_COLOR = '#ffc400'

/** Lines and polygons are measurements; so are points saved from the Measure tool. */
export function isMeasurement(annotation: Pick<Annotation, 'kind' | 'attributes'>): boolean {
  return (
    (annotation.kind ?? 'point') !== 'point' ||
    annotation.attributes?.[MEASURE_ATTRIBUTE] !== undefined
  )
}
export type ExportFormat = 'kml' | 'csv'

export interface AnnotationApi {
  list: (projectId: string, signal?: AbortSignal) => Promise<Annotation[]>
  create: (projectId: string, input: AnnotationCreate) => Promise<Annotation>
  update: (annotationId: string, patch: AnnotationUpdate) => Promise<Annotation>
  remove: (annotationId: string) => Promise<void>
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)
const finite = (value: unknown): value is number =>
  typeof value === 'number' && Number.isFinite(value)
const text = (value: unknown): string | null => (typeof value === 'string' ? value : null)

function parseAttributes(value: unknown): AnnotationAttributes {
  if (!isRecord(value)) return {}
  const attributes: AnnotationAttributes = {}
  for (const [key, entry] of Object.entries(value)) {
    if (
      entry === null ||
      typeof entry === 'string' ||
      typeof entry === 'boolean' ||
      finite(entry)
    ) {
      attributes[key] = entry
    }
  }
  return attributes
}

const KINDS: readonly AnnotationKind[] = ['point', 'line', 'polygon']
const orNull = (value: unknown): number | null => (finite(value) ? value : null)

/** `[[x, y, z|null], ...]`; null unless every vertex has a finite x and y. */
function parsePoints(value: unknown): [number, number, number | null][] | null {
  if (!Array.isArray(value) || value.length === 0) return null
  const points: [number, number, number | null][] = []
  for (const entry of value) {
    if (!Array.isArray(entry) || !finite(entry[0]) || !finite(entry[1])) return null
    points.push([entry[0], entry[1], orNull(entry[2])])
  }
  return points
}

function parseLonLat(value: unknown): [number, number][] | null {
  return parsePoints(value)?.map(([lon, lat]) => [lon, lat] as [number, number]) ?? null
}

function parseSegment(value: unknown): SegmentMeasurement | null {
  if (!isRecord(value) || !finite(value.length2d)) return null
  return {
    length2d: value.length2d,
    length3d: orNull(value.length3d),
    dz: orNull(value.dz),
    slopeDeg: orNull(value.slopeDeg),
    slopePercent: orNull(value.slopePercent),
  }
}

function parseMeasurements(value: unknown): AnnotationMeasurements | null {
  if (!isRecord(value)) return null
  return {
    unit: text(value.unit) ?? 'm',
    vertexCount: finite(value.vertexCount) ? value.vertexCount : 0,
    length2d: orNull(value.length2d),
    length3d: orNull(value.length3d),
    heightDiff: orNull(value.heightDiff),
    segments: Array.isArray(value.segments)
      ? value.segments.flatMap((segment) => parseSegment(segment) ?? [])
      : null,
    area: orNull(value.area),
    perimeter: orNull(value.perimeter),
    perimeter3d: orNull(value.perimeter3d),
  }
}

/** One annotation as the server sends it, or null when it cannot be placed on the map. */
export function parseAnnotation(value: unknown): Annotation | null {
  if (!isRecord(value)) return null
  const id = text(value.id)
  const { lon, lat } = value
  if (!id || !finite(lon) || !finite(lat)) return null
  const declared = KINDS.find((kind) => kind === value.kind) ?? 'point'
  const points = declared === 'point' ? null : parsePoints(value.points)
  const lonlat = declared === 'point' ? null : parseLonLat(value.lonlat)
  // A shape without usable vertices is still shown, as a point at its first vertex.
  const kind = points && lonlat && points.length === lonlat.length ? declared : 'point'
  return {
    id,
    projectId: text(value.projectId) ?? '',
    siteId: text(value.siteId) || null,
    title: text(value.title) ?? '',
    note: text(value.note) ?? '',
    lon,
    lat,
    x: finite(value.x) ? value.x : Number.NaN,
    y: finite(value.y) ? value.y : Number.NaN,
    z: finite(value.z) ? value.z : null,
    crs: text(value.crs) ?? '',
    attributes: parseAttributes(value.attributes),
    createdBy: text(value.createdBy) ?? '',
    createdAt: text(value.createdAt) ?? '',
    updatedAt: text(value.updatedAt) ?? text(value.createdAt) ?? '',
    kind,
    points: kind === 'point' ? null : points,
    lonlat: kind === 'point' ? null : lonlat,
    measurements: kind === 'point' ? null : parseMeasurements(value.measurements),
  }
}

function requireAnnotation(value: unknown): Annotation {
  const annotation = parseAnnotation(value)
  if (!annotation) throw new ApiError(200, 'BAD_RESPONSE', 'The annotation response is malformed.')
  return annotation
}

/** Keeps the annotations that have a position and drops anything malformed. */
export function parseAnnotations(body: unknown): Annotation[] {
  if (!Array.isArray(body)) {
    throw new ApiError(200, 'BAD_RESPONSE', 'The annotations response is malformed.')
  }
  return body.flatMap((entry) => parseAnnotation(entry) ?? [])
}

const projectPath = (projectId: string) =>
  `/api/projects/${encodeURIComponent(projectId)}/annotations`
const annotationPath = (annotationId: string) =>
  `/api/annotations/${encodeURIComponent(annotationId)}`

/** A plain link: the browser downloads the file with the session cookie. */
export function annotationExportUrl(projectId: string, format: ExportFormat): string {
  return `${projectPath(projectId)}/export?format=${format}`
}

export const annotationApi: AnnotationApi = {
  async list(projectId, signal) {
    return parseAnnotations(await apiFetch<unknown>(projectPath(projectId), { signal }))
  },
  async create(projectId, input) {
    return requireAnnotation(
      await apiFetch<unknown>(projectPath(projectId), { method: 'POST', body: input }),
    )
  },
  async update(annotationId, patch) {
    return requireAnnotation(
      await apiFetch<unknown>(annotationPath(annotationId), { method: 'PATCH', body: patch }),
    )
  },
  remove(annotationId) {
    return apiFetch(annotationPath(annotationId), { method: 'DELETE' })
  },
}
