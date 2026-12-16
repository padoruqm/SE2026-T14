import os from 'node:os'

import type { CDPSession, Page } from '@playwright/test'

// Read-only probes into the page. Potree 1.8.2 keeps its loading state on the
// `window.Potree` global: `lru` holds every loaded octree node (with the total point
// count) and `numNodesLoading` counts nodes whose bytes or decode are in flight.

declare global {
  interface Window {
    __bench: {
      firstPointsAt: number | null
      frameTimes: number[]
      /** The point cloud drawn last; weak, so the probe keeps nothing alive. */
      cloud: WeakRef<{ numVisiblePoints?: number }> | null
    }
  }
}

interface PotreeNode {
  /** The point cloud the node belongs to. */
  octreeGeometry?: object
  geometry?: { attributes: Record<string, { array: ArrayBufferView }> } | null
}

interface PotreeState {
  lru: {
    elements: number
    numPoints: number
    first: { node: PotreeNode; next: unknown } | null
  }
  numNodesLoading: number
  pointBudget: number
  PointCloudOctree?: { prototype: { updateMaterial: (...args: unknown[]) => unknown } }
}

/**
 * Record the time of every animation frame and note when the first points are
 * loaded, from page start. With `pointBudget`, Potree's global budget is forced to it
 * on every frame (the viewer sets 1 000 000 when it mounts).
 */
export async function installProbes(
  page: Page,
  pointBudget?: number,
  options: { frames?: boolean } = {},
): Promise<void> {
  await page.addInitScript(
    ([budget, frames]) => {
      window.__bench = { firstPointsAt: null, frameTimes: [], cloud: null }
      let patched = false
      const tick = (time: number) => {
        const potree = (window as unknown as { Potree?: PotreeState }).Potree
        if (budget && potree && potree.pointBudget !== budget) potree.pointBudget = budget
        // Potree calls updateMaterial on every drawn point cloud each frame.
        const prototype = potree?.PointCloudOctree?.prototype
        if (prototype && !patched) {
          patched = true
          const original = prototype.updateMaterial
          prototype.updateMaterial = function (this: object, ...args: unknown[]) {
            window.__bench.cloud = new WeakRef(this)
            return original.apply(this, args)
          }
        }
        if (window.__bench.firstPointsAt === null && (potree?.lru?.numPoints ?? 0) > 0) {
          window.__bench.firstPointsAt = performance.now()
        }
        // The leak audit leaves frames out: the list itself would grow the heap it measures.
        if (frames) window.__bench.frameTimes.push(time)
        if (window.__bench.frameTimes.length > 20_000) window.__bench.frameTimes.splice(0, 10_000)
        requestAnimationFrame(tick)
      }
      requestAnimationFrame(tick)
    },
    [pointBudget ?? 0, options.frames ?? true] as const,
  )
}

export interface LoadState {
  /** Loaded octree nodes held by Potree's global LRU. */
  nodes: number
  /** Point clouds those nodes belong to: more than the one on screen is a closed viewer's. */
  clouds: number
  /** Points in those nodes. */
  points: number
  /** Points Potree drew in the last frame (at most the point budget). */
  visiblePoints: number
  nodesLoading: number
  /**
   * Bytes of decoded point attributes (position, colour, intensity, ...) held by
   * those nodes, in MB. These typed arrays live outside the V8 heap.
   */
  pointBuffersMB: number
}

export function loadState(page: Page): Promise<LoadState> {
  return page.evaluate(() => {
    const potree = (window as unknown as { Potree?: PotreeState }).Potree
    let bytes = 0
    const clouds = new Set<unknown>()
    type Item = { node: PotreeNode; next: Item | null }
    for (let item = potree?.lru?.first as Item | null; item; item = item.next) {
      clouds.add(item.node.octreeGeometry)
      for (const attribute of Object.values(item.node.geometry?.attributes ?? {})) {
        bytes += attribute.array.byteLength
      }
    }
    return {
      nodes: potree?.lru?.elements ?? 0,
      clouds: clouds.size,
      points: potree?.lru?.numPoints ?? 0,
      visiblePoints: window.__bench.cloud?.deref()?.numVisiblePoints ?? 0,
      nodesLoading: potree?.numNodesLoading ?? 0,
      pointBuffersMB: bytes / (1024 * 1024),
    }
  })
}

/** Milliseconds from navigation start until the first points were loaded. */
export async function timeToFirstPoints(page: Page, timeoutMs = 5 * 60_000): Promise<number> {
  await page.waitForFunction(() => window.__bench.firstPointsAt !== null, null, {
    timeout: timeoutMs,
  })
  return page.evaluate(() => window.__bench.firstPointsAt!)
}

/**
 * Wait until nothing is loading and the loaded point count has not changed for
 * `stableMs`. Returns the page time (ms since navigation start) when it last changed.
 */
export async function waitUntilSettled(
  page: Page,
  stableMs = 2000,
  timeoutMs = 5 * 60_000,
): Promise<{ settledAt: number; state: LoadState }> {
  const deadline = Date.now() + timeoutMs
  let last = await loadState(page)
  let changedAt = await page.evaluate(() => performance.now())
  let stableSince = Date.now()
  while (Date.now() < deadline) {
    await page.waitForTimeout(250)
    const now = await loadState(page)
    if (now.points !== last.points || now.nodesLoading > 0) {
      changedAt = await page.evaluate(() => performance.now())
      stableSince = Date.now()
    } else if (now.points > 0 && Date.now() - stableSince >= stableMs) {
      return { settledAt: changedAt, state: now }
    }
    last = now
  }
  throw new Error(`Viewer did not settle within ${timeoutMs} ms`)
}

/** Scroll the wheel `steps` times over the canvas centre, then wait until loading settles. */
export async function zoomIn(page: Page, steps: number): Promise<LoadState> {
  const box = await page.locator('canvas').first().boundingBox()
  if (!box) throw new Error('No viewer canvas')
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  for (let step = 0; step < steps; step++) {
    await page.mouse.wheel(0, -100)
    await page.waitForTimeout(100)
  }
  return (await waitUntilSettled(page)).state
}

export interface FrameStats {
  /** Average frames per second. */
  fps: number
  /** 95th percentile and worst interval between two frames, ms. */
  p95FrameMs: number
  maxFrameMs: number
}

async function frameStats(page: Page, since: number): Promise<FrameStats> {
  return page.evaluate((start) => {
    const times = window.__bench.frameTimes.filter((time) => time >= start)
    const intervals = times.slice(1).map((time, index) => time - times[index]!)
    intervals.sort((a, b) => a - b)
    const span = times.length > 1 ? times.at(-1)! - times[0]! : 0
    return {
      fps: span > 0 ? ((times.length - 1) * 1000) / span : 0,
      p95FrameMs: intervals[Math.floor(intervals.length * 0.95)] ?? 0,
      maxFrameMs: intervals.at(-1) ?? 0,
    }
  }, since)
}

const pageNow = (page: Page) => page.evaluate(() => performance.now())

/**
 * Frames while the camera orbits: the left mouse button drags in a circle over the
 * canvas for `durationMs`, which makes Potree render and load nodes as the view changes.
 */
export async function orbitFps(page: Page, durationMs = 8000): Promise<FrameStats> {
  const canvas = page.locator('canvas').first()
  const box = await canvas.boundingBox()
  if (!box) throw new Error('No viewer canvas')
  const cx = box.x + box.width / 2
  const cy = box.y + box.height / 2
  const radius = Math.min(box.width, box.height) / 6

  await page.mouse.move(cx + radius, cy)
  const start = await pageNow(page)
  await page.mouse.down()
  const began = Date.now()
  for (let step = 0; Date.now() - began < durationMs; step++) {
    const angle = (step / 60) * 2 * Math.PI
    await page.mouse.move(cx + radius * Math.cos(angle), cy + radius * Math.sin(angle))
    await page.waitForTimeout(16)
  }
  const stats = await frameStats(page, start)
  await page.mouse.up()
  return stats
}

/** Frames with the camera still. */
export async function idleFps(page: Page, durationMs = 5000): Promise<FrameStats> {
  const start = await pageNow(page)
  await page.waitForTimeout(durationMs)
  return frameStats(page, start)
}

export interface HeapUsage {
  /**
   * JS objects on the V8 heap after a full garbage collection, in MB. Typed-array
   * contents are not included: see `LoadState.pointBuffersMB` for the point data.
   */
  usedMB: number
}

/** Force a garbage collection, then read the heap through the DevTools protocol. */
export async function heapAfterGc(session: CDPSession): Promise<HeapUsage> {
  await session.send('HeapProfiler.collectGarbage')
  const usage = await session.send('Runtime.getHeapUsage')
  return { usedMB: usage.usedSize / (1024 * 1024) }
}

export interface DomCounters {
  documents: number
  nodes: number
  jsEventListeners: number
}

/** Live documents, DOM nodes and JS event listeners in the renderer (after a GC). */
export async function domCounters(session: CDPSession): Promise<DomCounters> {
  const { documents, nodes, jsEventListeners } = await session.send('Memory.getDOMCounters')
  return { documents, nodes, jsEventListeners }
}

export interface Machine {
  cpu: string
  cores: number
  memoryGB: number
  os: string
  browser: string
  headless: boolean
  glMode: string
  gpu: string
  pointBudget: number | null
}

export async function describeMachine(page: Page): Promise<Machine> {
  const gpu = await page.evaluate(() => {
    const gl = document.createElement('canvas').getContext('webgl')
    if (!gl) return 'no WebGL'
    const info = gl.getExtension('WEBGL_debug_renderer_info')
    return String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER))
  })
  return {
    cpu: os.cpus()[0]?.model ?? 'unknown',
    cores: os.cpus().length,
    memoryGB: Math.round(os.totalmem() / 1024 ** 3),
    os: `${os.type()} ${os.release()} ${os.arch()}`,
    browser: `Chromium ${page.context().browser()?.version() ?? '?'}`,
    headless: !process.env.BENCH_HEADED,
    glMode: process.env.BENCH_GL ?? 'software',
    gpu,
    pointBudget: process.env.BENCH_POINT_BUDGET ? Number(process.env.BENCH_POINT_BUDGET) : null,
  }
}

/** Fail early when BENCH_GL=gpu silently fell back to software rendering. */
export function checkGlMode(machine: Machine): void {
  if (machine.glMode === 'gpu' && /SwiftShader|llvmpipe|no WebGL/i.test(machine.gpu)) {
    throw new Error(`BENCH_GL=gpu but the WebGL renderer is ${machine.gpu}`)
  }
}
