import { apiBaseUrl } from '@/shared/config'

import { MapApiError, errorFromResponse, isAbortError, networkError } from './errors'
import type {
  FootprintCollection,
  FootprintFeature,
  FootprintProperties,
  Limits,
  Site,
  SiteInput,
  SiteStatus,
  Tile,
  TileOverlap,
} from './types'

export interface UploadOptions {
  onProgress?: (fraction: number) => void
  signal?: AbortSignal
}

export interface MapApi {
  getLimits: () => Promise<Limits>
  getFootprints: (projectId: string) => Promise<FootprintCollection>
  uploadTile: (projectId: string, file: File, options?: UploadOptions) => Promise<Tile>
  createSite: (projectId: string, input: SiteInput) => Promise<Site>
  renameSite: (siteId: string, name: string) => Promise<Site>
  deleteSite: (siteId: string) => Promise<void>
  /** Remove a tile and its file; sites built from it become stale. Needs the lock. */
  deleteTile?: (projectId: string, tileId: string) => Promise<void>
}

const SITE_STATUSES: ReadonlySet<SiteStatus> = new Set([
  'empty',
  'building',
  'ready',
  'stale',
  'failed',
])

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null

const text = (value: unknown): string | null => (typeof value === 'string' && value ? value : null)
const count = (value: unknown): number =>
  typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : 0

function parseOverlaps(value: unknown): TileOverlap[] {
  if (!Array.isArray(value)) return []
  return value.flatMap((entry): TileOverlap[] => {
    const id = isRecord(entry) ? text(entry.id) : null
    const fraction = isRecord(entry) ? entry.fraction : null
    return id && typeof fraction === 'number' && fraction > 0 ? [{ id, fraction }] : []
  })
}

/** Fills the fields an older or mocked server may omit, so the map can rely on them. */
function parseProperties(raw: Record<string, unknown>): FootprintProperties | null {
  const id = text(raw.id)
  if (!id) return null
  const name = text(raw.name) ?? id
  switch (raw.kind) {
    case 'tile':
      return {
        kind: 'tile',
        id,
        name,
        pointCount: count(raw.pointCount),
        ...(typeof raw.sizeBytes === 'number' ? { sizeBytes: raw.sizeBytes } : {}),
        crs: text(raw.crs),
        crsMatchesProject: raw.crsMatchesProject !== false,
        layerId: text(raw.layerId),
        layerLabel: text(raw.layerLabel),
        inDefaultLayer: raw.inDefaultLayer !== false,
        overlaps: parseOverlaps(raw.overlaps),
      }
    case 'layer':
      return {
        kind: 'layer',
        id,
        name,
        tileCount: count(raw.tileCount),
        pointCount: count(raw.pointCount),
        crs: text(raw.crs),
        areaKm2: count(raw.areaKm2),
        isDefault: raw.isDefault === true,
      }
    case 'site':
      return {
        kind: 'site',
        id,
        name,
        status: SITE_STATUSES.has(raw.status as SiteStatus) ? (raw.status as SiteStatus) : 'empty',
        layerId: text(raw.layerId),
        pointCount:
          typeof raw.pointCount === 'number' && Number.isFinite(raw.pointCount)
            ? raw.pointCount
            : null,
      }
    default:
      return null
  }
}

function parseFeature(value: unknown): FootprintFeature | null {
  if (!isRecord(value) || !isRecord(value.geometry) || !isRecord(value.properties)) return null
  const { geometry } = value
  if (geometry.type !== 'Polygon' || !Array.isArray(geometry.coordinates)) return null
  const properties = parseProperties(value.properties)
  if (!properties) return null
  return {
    type: 'Feature',
    geometry: geometry as FootprintFeature['geometry'],
    properties,
  }
}

/** Keeps the polygons the map can draw and drops anything else the server may add. */
export function parseFootprints(body: unknown): FootprintCollection {
  const features = isRecord(body) && Array.isArray(body.features) ? body.features : null
  if (!features) throw new MapApiError(200, 'BAD_RESPONSE', 'The footprints response is malformed.')
  return {
    type: 'FeatureCollection',
    features: features.flatMap((feature) => parseFeature(feature) ?? []),
  }
}

function parseLimits(body: unknown): Limits {
  const max =
    typeof body === 'object' && body !== null && 'maxUploadBytes' in body
      ? body.maxUploadBytes
      : null
  if (typeof max !== 'number' || !(max > 0)) {
    throw new MapApiError(200, 'BAD_RESPONSE', 'The limits response is malformed.')
  }
  return { maxUploadBytes: max }
}

export function createHttpMapApi(baseUrl: string = apiBaseUrl): MapApi {
  async function send(path: string, init: RequestInit = {}): Promise<unknown> {
    let response: Response
    try {
      response = await fetch(`${baseUrl}${path}`, { credentials: 'same-origin', ...init })
    } catch (error) {
      if (isAbortError(error)) throw error
      throw networkError()
    }
    const body = response.status === 204 ? null : await response.json().catch(() => null)
    if (!response.ok) throw errorFromResponse(response.status, body)
    return body
  }

  function sendJson(path: string, method: string, payload: unknown): Promise<unknown> {
    return send(path, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  }

  const projectPath = (projectId: string) => `/api/projects/${encodeURIComponent(projectId)}`
  const sitePath = (siteId: string) => `/api/sites/${encodeURIComponent(siteId)}`

  return {
    async getLimits() {
      return parseLimits(await send('/api/limits'))
    },

    async getFootprints(projectId) {
      return parseFootprints(await send(`${projectPath(projectId)}/footprints`))
    },

    uploadTile(projectId, file, options = {}) {
      return uploadWithProgress(
        `${baseUrl}${projectPath(projectId)}/tiles`,
        file,
        options,
      ) as Promise<Tile>
    },

    async createSite(projectId, { name, polygon, layerId }) {
      const body = layerId ? { name, polygon, layerId } : { name, polygon }
      return (await sendJson(`${projectPath(projectId)}/sites`, 'POST', body)) as Site
    },

    async renameSite(siteId, name) {
      return (await sendJson(sitePath(siteId), 'PATCH', { name })) as Site
    },

    async deleteSite(siteId) {
      await send(sitePath(siteId), { method: 'DELETE' })
    },
    async deleteTile(projectId, tileId) {
      await send(`${projectPath(projectId)}/tiles/${encodeURIComponent(tileId)}`, {
        method: 'DELETE',
      })
    },
  }
}

/** fetch cannot report upload progress, so tiles go through XMLHttpRequest. */
function uploadWithProgress(url: string, file: File, options: UploadOptions): Promise<unknown> {
  const { onProgress, signal } = options
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('The upload was cancelled', 'AbortError'))
      return
    }
    const xhr = new XMLHttpRequest()
    const onAbort = () => xhr.abort()
    const finish = () => signal?.removeEventListener('abort', onAbort)

    xhr.open('POST', url)
    xhr.responseType = 'text'
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) onProgress?.(event.loaded / event.total)
    }
    xhr.onload = () => {
      finish()
      let body: unknown = null
      try {
        body = xhr.responseText ? JSON.parse(xhr.responseText) : null
      } catch {
        body = null
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(1)
        resolve(body)
      } else {
        reject(errorFromResponse(xhr.status, body))
      }
    }
    xhr.onerror = () => {
      finish()
      reject(networkError())
    }
    xhr.onabort = () => {
      finish()
      reject(new DOMException('The upload was cancelled', 'AbortError'))
    }
    signal?.addEventListener('abort', onAbort, { once: true })

    const form = new FormData()
    form.append('file', file, file.name)
    xhr.send(form)
  })
}
