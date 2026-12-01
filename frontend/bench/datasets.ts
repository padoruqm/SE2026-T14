import { readFile, stat } from 'node:fs/promises'
import { basename } from 'node:path'

import { request, type APIRequestContext } from '@playwright/test'

/**
 * A dataset to benchmark: either a local LAS/LAZ `file`, uploaded and converted on
 * first use, or the `id` of a point cloud that is already converted.
 */
export interface DatasetSpec {
  name: string
  file?: string
  id?: string
}

export interface BenchDataset {
  name: string
  id: string
  filename: string
  fileBytes: number | null
  pointCount: number | null
  crs: string | null
}

interface PointCloud {
  id: string
  filename: string
  status: string
  metadata: { pointCount: number | null; crs: string | null }
}

const API_URL = process.env.BENCH_API_URL ?? 'http://127.0.0.1:8000'
const JOB_POLL_MS = 2000

/** Read the dataset list from the JSON file named by BENCH_DATASETS. */
export async function readDatasetSpecs(): Promise<DatasetSpec[]> {
  const path = process.env.BENCH_DATASETS
  if (!path) {
    throw new Error(
      'Set BENCH_DATASETS to a JSON file listing the datasets (see docs/benchmarks.md)',
    )
  }
  const specs = JSON.parse(await readFile(path, 'utf-8')) as DatasetSpec[]
  if (!Array.isArray(specs) || specs.some((spec) => !spec.name || !(spec.file || spec.id))) {
    throw new Error(`${path} must be a list of { name, file } or { name, id }`)
  }
  return specs
}

async function json<T>(response: Awaited<ReturnType<APIRequestContext['get']>>): Promise<T> {
  if (!response.ok()) {
    throw new Error(`${response.url()} returned ${response.status()}: ${await response.text()}`)
  }
  return (await response.json()) as T
}

async function waitForJob(api: APIRequestContext, jobId: string): Promise<void> {
  for (;;) {
    const job = await json<{ state: string; error: { message: string } | null }>(
      await api.get(`/api/job/${jobId}`),
    )
    if (job.state === 'succeeded') return
    if (job.state === 'failed' || job.state === 'cancelled') {
      throw new Error(`Conversion ${jobId} ${job.state}: ${job.error?.message ?? 'no message'}`)
    }
    await new Promise((resolve) => setTimeout(resolve, JOB_POLL_MS))
  }
}

async function uploadAndConvert(api: APIRequestContext, file: string): Promise<PointCloud> {
  const uploaded = await json<PointCloud>(
    await api.post('/api/upload', {
      multipart: {
        file: {
          name: basename(file),
          mimeType: 'application/octet-stream',
          buffer: await readFile(file),
        },
      },
      timeout: 0,
    }),
  )
  const job = await json<{ id: string }>(
    await api.post(`/api/pointcloud/${uploaded.id}/convert`, { data: {} }),
  )
  await waitForJob(api, job.id)
  return json<PointCloud>(await api.get(`/api/pointcloud/${uploaded.id}`))
}

/**
 * Return a converted point cloud for `spec`. A file is matched by name against the
 * point clouds already on the server, so repeated runs do not upload it again.
 */
export async function ensureDataset(spec: DatasetSpec): Promise<BenchDataset> {
  const api = await request.newContext({ baseURL: API_URL })
  try {
    let found: PointCloud | undefined
    if (spec.id) {
      found = await json<PointCloud>(await api.get(`/api/pointcloud/${spec.id}`))
    } else {
      const name = basename(spec.file!)
      const existing = await json<PointCloud[]>(await api.get('/api/pointcloud'))
      found =
        existing.find((item) => item.filename === name && item.status === 'ready') ??
        (await uploadAndConvert(api, spec.file!))
    }
    if (found.status !== 'ready') throw new Error(`${spec.name} is ${found.status}, not ready`)

    return {
      name: spec.name,
      id: found.id,
      filename: found.filename,
      fileBytes: spec.file ? (await stat(spec.file)).size : null,
      pointCount: found.metadata.pointCount,
      crs: found.metadata.crs,
    }
  } finally {
    await api.dispose()
  }
}
