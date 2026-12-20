import { apiFetch } from '@/shared/http'

/** What the server tells about a local file from its LAS header (POST /api/inspect). */
export interface InspectedFile {
  index: number
  name: string
  sizeBytes: number | null
  status: 'ok' | 'invalid' | 'no_crs' | 'unsupported' | 'incomplete'
  error: string | null
  pointCount: number | null
  crs: string | null
  footprint: [number, number][] | null
  layerId: string | null
  layerLabel: string | null
  overlaps: { index: number; fraction: number }[]
}

export interface InspectedLayer {
  id: string
  label: string
  crs: string
  fileIndexes: number[]
  pointCount: number
  areaKm2: number
  isDefault: boolean
}

export interface Inspection {
  /** The local files, by `InspectedFile.index`. */
  files: File[]
  results: InspectedFile[]
  layers: InspectedLayer[]
  /** Files left out before asking the server (DEMs, reports, ...). */
  skipped: number
}

const POINT_CLOUD = /\.(las|laz)$/i
const PROBE = 375
const MAX_HEAD = 1024 * 1024
const BATCH = 200

export const isPointCloudName = (name: string) => POINT_CLOUD.test(name)

function toBase64(bytes: Uint8Array): string {
  let binary = ''
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
  }
  return btoa(binary)
}

/**
 * The start of a LAS/LAZ file up to its point data: header and VLRs, where the bounds, the
 * point count and the CRS are. A few hundred bytes to a few KB; the points are never read.
 */
export async function readHead(file: File): Promise<Uint8Array> {
  const probe = new Uint8Array(await file.slice(0, PROBE).arrayBuffer())
  const isLas = probe.length >= 100 && String.fromCharCode(...probe.subarray(0, 4)) === 'LASF'
  if (!isLas) return probe
  const offset = new DataView(probe.buffer).getUint32(96, true)
  if (offset <= probe.length) return probe
  return new Uint8Array(await file.slice(0, Math.min(offset, MAX_HEAD)).arrayBuffer())
}

export const displayName = (file: File) => file.webkitRelativePath || file.name

/** Read the headers of the chosen files and ask the server for footprints and survey layers. */
export async function inspectFiles(chosen: readonly File[]): Promise<Inspection> {
  const files = chosen
    .filter((file) => isPointCloudName(file.name))
    .sort((a, b) => displayName(a).localeCompare(displayName(b), undefined, { numeric: true }))
  const skipped = chosen.length - files.length
  const results: InspectedFile[] = []
  let layers: InspectedLayer[] = []
  // One request for the whole set so layers and overlaps cover every file; batches only for
  // very large folders (layers are then per batch, which is acceptable at that size).
  for (let start = 0; start < files.length; start += BATCH) {
    const batch = files.slice(start, start + BATCH)
    const body = {
      files: await Promise.all(
        batch.map(async (file) => ({
          name: file.name,
          size: file.size,
          head: toBase64(await readHead(file)),
        })),
      ),
    }
    const answer = await apiFetch<{ files: InspectedFile[]; layers: InspectedLayer[] }>(
      '/api/inspect',
      { method: 'POST', body },
    )
    for (const result of answer.files)
      results.push({
        ...result,
        index: result.index + start,
        overlaps: result.overlaps.map((o) => ({ ...o, index: o.index + start })),
      })
    layers = layers.concat(
      answer.layers.map((layer) => ({
        ...layer,
        id: `${layer.id}_${start}`,
        fileIndexes: layer.fileIndexes.map((i) => i + start),
      })),
    )
  }
  for (const result of results) {
    const layer = layers.find((l) => l.fileIndexes.includes(result.index))
    result.layerId = layer?.id ?? null
  }
  return { files, results, layers, skipped }
}
