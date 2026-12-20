import { readFile, stat } from 'node:fs/promises'
import { basename } from 'node:path'

import { request, type APIRequestContext, type BrowserContext } from '@playwright/test'

/**
 * A dataset to benchmark, one of:
 * - `file`: a local LAS/LAZ file, uploaded (`POST /api/upload`) and converted on first use;
 * - `site`: local tiles uploaded into a project of their own, and a site built from them
 *   (`polygon` is a WGS84 ring of [lon, lat]); the site's dataset is what gets opened;
 * - `id`: a point cloud that is already converted.
 */
export interface DatasetSpec {
  name: string
  file?: string
  site?: { tiles: string[]; polygon: [number, number][] }
  id?: string
}

/** Server-side cost of preparing a dataset, measured from the client (wall clock). */
export interface Preparation {
  kind: 'convert' | 'site-build'
  /** Uploading the file or all the tiles, ms. */
  uploadMs: number
  /** From the convert or build request until its job succeeded, ms (polled every 250 ms). */
  processMs: number
}

export interface BenchDataset {
  name: string
  id: string
  filename: string
  fileBytes: number | null
  pointCount: number | null
  crs: string | null
  /** Null when an existing dataset was reused. */
  preparation: Preparation | null
  /** The page showing it in 3D (a site's 3D view); null for a bare point cloud, which the
   * app no longer opens on its own. */
  viewerPath: string | null
}

interface PointCloud {
  id: string
  filename: string
  status: string
  metadata: { pointCount: number | null; crs: string | null }
}

interface Project {
  id: string
  name: string
}

interface Site {
  id: string
  projectId: string
  name: string
  status: string
  datasetId: string | null
  pointCount: number | null
  crs: string
}

const API_URL = process.env.BENCH_API_URL ?? 'http://127.0.0.1:8000'
const USER = process.env.BENCH_USER ?? 'e'
const PASSWORD = process.env.BENCH_PASSWORD ?? 'e'
const JOB_POLL_MS = 250

/** A whole number from the environment; anything else, or less than `min`, stops the run. */
export function envCount(name: string, fallback: number, min: number): number {
  const value = Number(process.env[name] || fallback)
  if (!Number.isInteger(value) || value < min) {
    throw new Error(`${name} must be a whole number of at least ${min}, got ${process.env[name]}`)
  }
  return value
}

/**
 * The items a comma-separated filter variable names (by a part of their name), or all of them
 * when it is not set. A filter that matches nothing is an error: a run that measures nothing
 * must not pass.
 */
export function selectByName<T extends { name: string }>(variable: string, items: T[]): T[] {
  const filter = process.env[variable]
  const parts = filter?.split(',').filter(Boolean)
  const selected = parts ? items.filter(({ name }) => parts.some((p) => name.includes(p))) : items
  if (!selected.length) {
    const names = items.map(({ name }) => name).join(', ') || 'none'
    throw new Error(
      filter === undefined
        ? 'There is nothing to run: the list is empty'
        : `${variable}="${filter}" matches nothing. Available: ${names}`,
    )
  }
  return selected
}

/** Read the dataset list from the JSON file named by BENCH_DATASETS, filtered by BENCH_ONLY. */
export async function readDatasetSpecs(): Promise<DatasetSpec[]> {
  const path = process.env.BENCH_DATASETS
  if (!path) {
    throw new Error(
      'Set BENCH_DATASETS to a JSON file listing the datasets (see docs/benchmarks.md)',
    )
  }
  const specs = JSON.parse(await readFile(path, 'utf-8')) as DatasetSpec[]
  if (
    !Array.isArray(specs) ||
    specs.some((spec) => !spec.name || !(spec.file || spec.id || spec.site))
  ) {
    throw new Error(`${path} must be a list of { name, file }, { name, site } or { name, id }`)
  }
  return selectByName('BENCH_ONLY', specs)
}

type Response = Awaited<ReturnType<APIRequestContext['get']>>

async function json<T>(response: Response): Promise<T> {
  if (!response.ok()) {
    throw new Error(`${response.url()} returned ${response.status()}: ${await response.text()}`)
  }
  return (await response.json()) as T
}

const credentials = () => ({ data: { username: USER, password: PASSWORD } })

/** Log a browser context in, so the app opens without the login page. */
export async function logIn(context: BrowserContext): Promise<void> {
  // context.request shares the context's cookie jar and goes through the frontend origin.
  await json(await context.request.post('/api/auth/login', credentials()))
}

async function waitForJob(api: APIRequestContext, jobId: string): Promise<void> {
  for (;;) {
    const job = await json<{ state: string; error: { message: string } | null }>(
      await api.get(`/api/job/${jobId}`),
    )
    if (job.state === 'succeeded') return
    if (job.state === 'failed' || job.state === 'cancelled') {
      throw new Error(`Job ${jobId} ${job.state}: ${job.error?.message ?? 'no message'}`)
    }
    await new Promise((resolve) => setTimeout(resolve, JOB_POLL_MS))
  }
}

async function multipartFile(file: string) {
  return {
    multipart: {
      file: {
        name: basename(file),
        mimeType: 'application/octet-stream',
        buffer: await readFile(file),
      },
    },
    timeout: 0,
  }
}

async function uploadAndConvert(
  api: APIRequestContext,
  file: string,
): Promise<{ cloud: PointCloud; preparation: Preparation }> {
  const startedUpload = Date.now()
  const uploaded = await json<PointCloud>(await api.post('/api/upload', await multipartFile(file)))
  const uploadMs = Date.now() - startedUpload
  const startedJob = Date.now()
  const job = await json<{ id: string }>(
    await api.post(`/api/pointcloud/${uploaded.id}/convert`, { data: {} }),
  )
  await waitForJob(api, job.id)
  const processMs = Date.now() - startedJob
  return {
    cloud: await json<PointCloud>(await api.get(`/api/pointcloud/${uploaded.id}`)),
    preparation: { kind: 'convert', uploadMs, processMs },
  }
}

/**
 * A project named after the dataset holds the tiles and one site. It is reused when
 * its site is ready; otherwise it is deleted and built again.
 */
async function ensureSite(
  api: APIRequestContext,
  spec: DatasetSpec,
): Promise<{ site: Site; preparation: Preparation | null }> {
  const projectName = `bench ${spec.name}`
  const siteName = 'bench'
  const projects = await json<Project[]>(await api.get('/api/projects'))
  const existing = projects.find((project) => project.name === projectName)
  if (existing) {
    const sites = await json<Site[]>(await api.get(`/api/projects/${existing.id}/sites`))
    const ready = sites.find((site) => site.status === 'ready' && site.datasetId)
    if (ready) return { site: ready, preparation: null }
    await json(await api.post(`/api/projects/${existing.id}/lock`))
    const deleted = await api.delete(`/api/projects/${existing.id}`)
    if (!deleted.ok()) throw new Error(`Could not delete ${projectName}: ${deleted.status()}`)
  }

  const project = await json<Project>(
    await api.post('/api/projects', { data: { name: projectName } }),
  )
  await json(await api.post(`/api/projects/${project.id}/lock`))
  try {
    const startedUpload = Date.now()
    for (const tile of spec.site!.tiles) {
      await json(await api.post(`/api/projects/${project.id}/tiles`, await multipartFile(tile)))
    }
    const uploadMs = Date.now() - startedUpload
    const created = await json<Site>(
      await api.post(`/api/projects/${project.id}/sites`, {
        data: { name: siteName, polygon: spec.site!.polygon },
      }),
    )
    const startedJob = Date.now()
    const job = await json<{ id: string }>(await api.post(`/api/sites/${created.id}/build`))
    await waitForJob(api, job.id)
    const processMs = Date.now() - startedJob
    return {
      site: await json<Site>(await api.get(`/api/sites/${created.id}`)),
      preparation: { kind: 'site-build', uploadMs, processMs },
    }
  } finally {
    await api.delete(`/api/projects/${project.id}/lock`)
  }
}

/**
 * Return a converted point cloud for `spec`. A file is matched by name against the
 * point clouds already on the server, and a site by its project's name, so repeated
 * runs do not upload or build again.
 */
export async function ensureDataset(spec: DatasetSpec): Promise<BenchDataset> {
  const api = await request.newContext({ baseURL: API_URL })
  try {
    await json(await api.post('/api/auth/login', credentials()))

    if (spec.site) {
      const { site, preparation } = await ensureSite(api, spec)
      const sizes = await Promise.all(spec.site.tiles.map(async (tile) => (await stat(tile)).size))
      return {
        name: spec.name,
        id: site.datasetId!,
        filename: spec.site.tiles.map((tile) => basename(tile)).join(', '),
        fileBytes: sizes.reduce((sum, size) => sum + size, 0),
        pointCount: site.pointCount,
        crs: site.crs,
        preparation,
        viewerPath: `/projects/${site.projectId}/sites/${site.id}`,
      }
    }

    let found: PointCloud
    let preparation: Preparation | null = null
    if (spec.id) {
      found = await json<PointCloud>(await api.get(`/api/pointcloud/${spec.id}`))
    } else {
      const name = basename(spec.file!)
      const existing = await json<PointCloud[]>(await api.get('/api/pointcloud'))
      const ready = existing.find((item) => item.filename === name && item.status === 'ready')
      if (ready) {
        found = ready
      } else {
        ;({ cloud: found, preparation } = await uploadAndConvert(api, spec.file!))
      }
    }
    if (found.status !== 'ready') throw new Error(`${spec.name} is ${found.status}, not ready`)

    return {
      name: spec.name,
      id: found.id,
      filename: found.filename,
      fileBytes: spec.file ? (await stat(spec.file)).size : null,
      pointCount: found.metadata.pointCount,
      crs: found.metadata.crs,
      preparation,
      viewerPath: null,
    }
  } finally {
    await api.dispose()
  }
}
