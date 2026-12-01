import os from 'node:os'

import type { CDPSession, Page } from '@playwright/test'

// Read-only probes into the page. Potree 1.8.2 keeps its loading state on the
// `window.Potree` global: `lru` holds every loaded octree node (with the total point
// count) and `numNodesLoading` counts nodes whose bytes or decode are in flight.

declare global {
  interface Window {
    __bench: { firstPointsAt: number | null; frames: number }
  }
}

interface PotreeNode {
  geometry?: { attributes: Record<string, { array: ArrayBufferView }> } | null
}

interface PotreeState {
  lru: {
    elements: number
    numPoints: number
    first: { node: PotreeNode; next: unknown } | null
  }
  numNodesLoading: number
}

/** Count animation frames and note when the first points are loaded, from page start. */
export async function installProbes(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.__bench = { firstPointsAt: null, frames: 0 }
    const tick = () => {
      const potree = (window as unknown as { Potree?: PotreeState }).Potree
      if (window.__bench.firstPointsAt === null && (potree?.lru?.numPoints ?? 0) > 0) {
        window.__bench.firstPointsAt = performance.now()
      }
      window.__bench.frames++
      requestAnimationFrame(tick)
    }
    requestAnimationFrame(tick)
  })
}

export interface LoadState {
  /** Loaded octree nodes held by Potree's global LRU. */
  nodes: number
  /** Points in those nodes. */
  points: number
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
    type Item = { node: PotreeNode; next: Item | null }
    for (let item = potree?.lru?.first as Item | null; item; item = item.next) {
      for (const attribute of Object.values(item.node.geometry?.attributes ?? {})) {
        bytes += attribute.array.byteLength
      }
    }
    return {
      nodes: potree?.lru?.elements ?? 0,
      points: potree?.lru?.numPoints ?? 0,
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

/**
 * Average frames per second while the camera orbits: the left mouse button drags
 * in a circle over the canvas for `durationMs`, which makes Potree render and
 * load nodes as the view changes.
 */
export async function orbitFps(page: Page, durationMs = 8000): Promise<number> {
  const canvas = page.locator('canvas').first()
  const box = await canvas.boundingBox()
  if (!box) throw new Error('No viewer canvas')
  const cx = box.x + box.width / 2
  const cy = box.y + box.height / 2
  const radius = Math.min(box.width, box.height) / 6

  const start = await page.evaluate(() => ({ frames: window.__bench.frames, t: performance.now() }))
  await page.mouse.move(cx + radius, cy)
  await page.mouse.down()
  const began = Date.now()
  for (let step = 0; Date.now() - began < durationMs; step++) {
    const angle = (step / 60) * 2 * Math.PI
    await page.mouse.move(cx + radius * Math.cos(angle), cy + radius * Math.sin(angle))
    await page.waitForTimeout(16)
  }
  await page.mouse.up()
  const end = await page.evaluate(() => ({ frames: window.__bench.frames, t: performance.now() }))
  return ((end.frames - start.frames) * 1000) / (end.t - start.t)
}

/** Average frames per second with the camera still. */
export async function idleFps(page: Page, durationMs = 5000): Promise<number> {
  const start = await page.evaluate(() => ({ frames: window.__bench.frames, t: performance.now() }))
  await page.waitForTimeout(durationMs)
  const end = await page.evaluate(() => ({ frames: window.__bench.frames, t: performance.now() }))
  return ((end.frames - start.frames) * 1000) / (end.t - start.t)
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

export interface Machine {
  cpu: string
  cores: number
  memoryGB: number
  os: string
  browser: string
  gpu: string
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
    gpu,
  }
}
