import type { Job } from '@/api/generated'
import type { Recipe } from '@/features/editor-tools/recipe'
import { apiFetch } from '@/shared/http'

export type SiteStatus = 'empty' | 'building' | 'ready' | 'stale' | 'failed'

export interface SiteBounds {
  minX: number
  minY: number
  minZ: number
  maxX: number
  maxY: number
  maxZ: number
}

export type { Recipe }

/** `GET /api/sites/{id}` (SPEC section 6, Sites). */
export interface Site {
  id: string
  projectId: string
  name: string
  /** The survey layer the site is built from. */
  layerId: string
  /** The CRS of the site's layer: the recipe coordinates and the dataset use it. */
  crs: string
  /** Closed ring of [lon, lat] (WGS84). */
  polygon: [number, number][]
  /** The same closed ring in `crs`. */
  polygonCrs: [number, number][]
  status: SiteStatus
  /** Why the last build failed (`interrupted` after a server restart). */
  error: string | null
  recipe: Recipe
  datasetId: string | null
  /** Set when the site has a dataset: the `metadata.json` of its Potree octree. */
  viewerUrl: string | null
  pointCount: number | null
  bounds: SiteBounds | null
  tileIds: string[]
  createdBy: string
  createdAt: string
  updatedAt: string
  /** A free note by the editors; null when there is none. */
  note?: string | null
}

/** The jobs a site starts: a build (`resultId` is the new dataset) or an export (the export id). */
export type SiteJob = Job & { type: 'site-build' | 'export' }

export type ExportFormat = 'laz' | 'las'

const projectPath = (id: string) => `/api/projects/${encodeURIComponent(id)}`
const sitePath = (id: string) => `/api/sites/${encodeURIComponent(id)}`

export function listSites(projectId: string, signal?: AbortSignal): Promise<Site[]> {
  return apiFetch<Site[]>(`${projectPath(projectId)}/sites`, { signal })
}

export function getSite(siteId: string, signal?: AbortSignal): Promise<Site> {
  return apiFetch<Site>(sitePath(siteId), { signal })
}

/** The site's note ("" clears it); needs the project lock. */
export function setSiteNote(siteId: string, note: string): Promise<Site> {
  return apiFetch<Site>(sitePath(siteId), { method: 'PATCH', body: { note } })
}

/** How big a build would be, from the tiles the site covers (before its recipe). */
export interface SizeEstimate {
  points: number
  tiles: number
  areaM2: number
  /** `warn`: slow; `over`: Build is refused. */
  level: 'ok' | 'warn' | 'over'
  warnPoints: number
  maxPoints: number
}

export function getSiteEstimate(siteId: string, signal?: AbortSignal): Promise<SizeEstimate> {
  return apiFetch<SizeEstimate>(`${sitePath(siteId)}/estimate`, { signal })
}

export function buildSite(siteId: string, signal?: AbortSignal): Promise<SiteJob> {
  return apiFetch<SiteJob>(`${sitePath(siteId)}/build`, { method: 'POST', signal })
}

export function exportSite(
  siteId: string,
  body: { format: ExportFormat; note?: string | null },
  signal?: AbortSignal,
): Promise<SiteJob> {
  const note = body.note?.trim()
  return apiFetch<SiteJob>(`${sitePath(siteId)}/exports`, {
    method: 'POST',
    body: note ? { format: body.format, note } : { format: body.format },
    signal,
  })
}
