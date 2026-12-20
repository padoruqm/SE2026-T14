import { apiBaseUrl } from '@/shared/config'
import { apiFetch } from '@/shared/http'
import type { Job } from '@/api/generated'

export type ExportFormat = 'laz' | 'las'

export interface ExportBounds {
  minX: number
  minY: number
  minZ: number
  maxX: number
  maxY: number
  maxZ: number
}

/** `GET /api/exports/{id}` (SPEC section 6, Exports): an immutable snapshot of a site's dataset. */
export interface ExportRecord {
  id: string
  projectId: string
  projectName: string
  siteId: string
  siteName: string
  filename: string
  format: ExportFormat
  sizeBytes: number
  pointCount: number
  bounds: ExportBounds
  crs: string | null
  /** The classes the recipe keeps; null keeps all of them. */
  classesKept: number[] | null
  recipe: { version: 1; ops: unknown[] }
  note: string | null
  hidden: boolean
  createdBy: string
  createdAt: string
  /** `/api/exports/{id}/download` */
  downloadUrl: string
  /**
   * The site's closed WGS84 ring at export time (`[lon, lat]`), null when unknown. Older servers
   * omit this and the fields below.
   */
  polygon?: [number, number][] | null
  /** The same ring in `crs`. */
  polygonCrs?: [number, number][] | null
  layerId?: string | null
  layerLabel?: string | null
  /** `export`: recorded by the export; `site`: copied from the site later (it may have moved). */
  extentSource?: 'export' | 'site' | null
  /** Orphans: the site it was made from, or its project, no longer exists. */
  siteDeleted?: boolean
  projectDeleted?: boolean
  /** The read-only 3D view of the file once prepared (`prepareExportView`), else null. */
  viewerUrl?: string | null
}

/** Why an export stands alone, or null while its site exists. */
export function orphanReason(record: ExportRecord): string | null {
  if (record.projectDeleted) return 'Its project was deleted'
  if (record.siteDeleted) return 'Its site was deleted'
  return null
}

/** Start (or find) the job preparing the read-only 3D view of an export's own file. */
export function prepareExportView(id: string): Promise<Job> {
  return apiFetch<Job>(`${exportPath(id)}/viewer`, { method: 'POST' })
}

export interface ExportQuery {
  projectId?: string | null
  siteId?: string | null
  /** Editors only; the server ignores it for viewers. */
  includeHidden?: boolean
}

const exportPath = (id: string) => `/api/exports/${encodeURIComponent(id)}`

export function listExports(
  query: ExportQuery = {},
  signal?: AbortSignal,
): Promise<ExportRecord[]> {
  const params = new URLSearchParams()
  if (query.projectId) params.set('projectId', query.projectId)
  if (query.siteId) params.set('siteId', query.siteId)
  if (query.includeHidden) params.set('includeHidden', 'true')
  const search = params.toString()
  return apiFetch<ExportRecord[]>(`/api/exports${search ? `?${search}` : ''}`, { signal })
}

export function getExport(id: string, signal?: AbortSignal): Promise<ExportRecord> {
  return apiFetch<ExportRecord>(exportPath(id), { signal })
}

export function setExportHidden(id: string, hidden: boolean): Promise<ExportRecord> {
  return apiFetch<ExportRecord>(exportPath(id), { method: 'PATCH', body: { hidden } })
}

export function deleteExport(id: string): Promise<void> {
  return apiFetch(exportPath(id), { method: 'DELETE' })
}

/** Absolute URL of the file: a plain link, so the browser downloads it with the session cookie. */
export function downloadHref(record: Pick<ExportRecord, 'id' | 'downloadUrl'>): string {
  const path = record.downloadUrl || `${exportPath(record.id)}/download`
  return path.startsWith('/') ? `${apiBaseUrl}${path}` : path
}

/** Newest first, the order the server uses; ties keep the id order so the list is stable. */
export function sortNewestFirst(records: readonly ExportRecord[]): ExportRecord[] {
  return [...records].sort(
    (a, b) => b.createdAt.localeCompare(a.createdAt) || b.id.localeCompare(a.id),
  )
}

/** One ZIP of several exports (stored, not recompressed), as a plain link like `downloadHref`. */
export function archiveHref(ids: readonly string[]): string {
  return `${apiBaseUrl}/api/exports/archive?ids=${ids.map(encodeURIComponent).join(',')}`
}
