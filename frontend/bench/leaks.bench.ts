import { readFileSync } from 'node:fs'

import { expect, test, type CDPSession, type Page } from '@playwright/test'

import { envCount, logIn, selectByName } from './datasets'
import { domCounters, heapAfterGc, installProbes, loadState, waitUntilSettled } from './metrics'
import { markdownTable, round, saveResults } from './report'

// Memory leak audit of the current app: the same round trip is repeated in one page and the
// state after it is compared across cycles. Needs a running stack with a project of two built
// sites and an export (BENCH_LEAK_IDS: a JSON file {project, flat, small, export}).
// See docs/benchmarks.md.

/** Cycles left out of the trend: caches, lazy chunks and JIT settle in them. */
const WARMUP = 2
/** More than the warm-up, or the trend would compare a cycle with itself. */
const CYCLES = envCount('BENCH_CYCLES', 12, WARMUP + 1)
const MAX_HEAP_GROWTH_MB = Number(process.env.BENCH_MAX_HEAP_GROWTH_MB ?? 8)
const MAX_NODE_GROWTH = Number(process.env.BENCH_MAX_NODE_GROWTH ?? 400)
const MAX_LISTENER_GROWTH = Number(process.env.BENCH_MAX_LISTENER_GROWTH ?? 60)

const ids = JSON.parse(
  readFileSync(process.env.BENCH_LEAK_IDS ?? '/tmp/pce-leak-ids.json', 'utf8'),
) as {
  project: string
  flat: string
  small: string
  export: string
}
const MAP = `/?project=${ids.project}`
const site = (id: string) => `/projects/${ids.project}/sites/${id}`

declare global {
  interface Window {
    __gl: {
      contexts: { ref: WeakRef<WebGLRenderingContext | WebGL2RenderingContext>; stack: string }[]
    }
  }
}

/** Track every WebGL context the page makes, weakly, to count the ones still alive. */
async function trackContexts(page: Page): Promise<void> {
  await page.addInitScript(() => {
    window.__gl = { contexts: [] }
    const original = HTMLCanvasElement.prototype.getContext
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, ...args: never[]) {
      const context = (original as (...a: never[]) => unknown).apply(this, args)
      if (context && /webgl/i.test(String(args[0]))) {
        window.__gl.contexts.push({
          ref: new WeakRef(context as WebGLRenderingContext),
          stack: new Error().stack ?? '',
        })
      }
      return context
    } as typeof original
  })
}

/** Contexts not collected and not lost: each holds GPU memory. */
const liveContexts = (page: Page) =>
  page.evaluate(
    () =>
      window.__gl.contexts.filter(({ ref }) => {
        const context = ref.deref()
        return context && !context.isContextLost()
      }).length,
  )

interface Sample {
  heapMB: number
  nodes: number
  listeners: number
  potreeNodes: number
  clouds: number
  pointBuffersMB: number
  webgl: number
}

async function sample(page: Page, session: CDPSession): Promise<Sample> {
  // Work in flight (range requests, decodes, debounced saves) finishes first.
  await page.waitForTimeout(800)
  const heap = await heapAfterGc(session)
  const dom = await domCounters(session)
  const state = await loadState(page)
  return {
    heapMB: heap.usedMB,
    nodes: dom.nodes,
    listeners: dom.jsEventListeners,
    potreeNodes: state.nodes,
    clouds: state.clouds,
    pointBuffersMB: state.pointBuffersMB,
    webgl: await liveContexts(page),
  }
}

/** Navigate inside the single-page app, so the page (and any leak) survives. */
async function go(page: Page, path: string): Promise<void> {
  await page.evaluate((target) => {
    history.pushState({}, '', target)
    dispatchEvent(new PopStateEvent('popstate'))
  }, path)
  await page.waitForURL((url) => url.pathname + url.search === path)
}

async function onMap(page: Page): Promise<void> {
  await expect(page.locator('[data-testid="footprint-map"]')).toBeVisible()
  await expect(page.locator('.editor-stage')).toHaveCount(0)
}

async function in3d(page: Page): Promise<void> {
  await expect(page.locator('.editor-stage canvas')).toBeVisible({ timeout: 60_000 })
  await waitUntilSettled(page, 1500)
}

interface Scenario {
  name: string
  /** Where each cycle starts and ends: the state that is measured. */
  start: string
  /** Point clouds open at `start`: 0 on the map, 1 in 3D. Nodes of any other are a leak. */
  openClouds: 0 | 1
  ready: (page: Page) => Promise<void>
  /** One round trip, back at `start`. */
  cycle: (page: Page) => Promise<void>
}

const SCENARIOS: Scenario[] = [
  {
    name: 'Map → 3D site → map',
    start: MAP,
    openClouds: 0,
    ready: onMap,
    async cycle(page) {
      await go(page, site(ids.flat))
      await in3d(page)
      await go(page, MAP)
      await onMap(page)
    },
  },
  {
    name: 'Switch sites in 3D',
    start: site(ids.flat),
    openClouds: 1,
    ready: in3d,
    async cycle(page) {
      await go(page, site(ids.small))
      await in3d(page)
      await go(page, site(ids.flat))
      await in3d(page)
    },
  },
  {
    name: '3D tabs, hotkeys and tools',
    start: site(ids.flat),
    openClouds: 1,
    ready: in3d,
    async cycle(page) {
      const canvas = page.locator('.editor-stage canvas')
      for (const tab of [
        'Camera',
        'Display',
        'Measure',
        'Annotate',
        'Cut',
        'Filter',
        'Polygon',
        'Recipe',
        'Info',
      ]) {
        await page.getByRole('tab', { name: tab, exact: true }).click()
      }
      await canvas.click({ position: { x: 20, y: 20 } })
      // Every toggle twice (back where it was); colour mode and background round 12 times,
      // a multiple of the number of modes, so the view ends as it started.
      for (const key of ['x', 'h', 'l', 'p', 'o', 'c', 'x', 'h', 'l', 'p', 'o', 'c']) {
        await page.keyboard.press(key)
      }
      for (const key of [...'kkkkkkkkkkkk', ...'bbbbbbbbbb']) {
        await page.keyboard.press(key)
      }
      // The hotkey sheet, opened and closed.
      await page.keyboard.press('?')
      await expect(page.getByRole('dialog', { name: 'Hotkeys' })).toBeVisible()
      await page.keyboard.press('?')
      await expect(page.getByRole('dialog', { name: 'Hotkeys' })).toHaveCount(0)
    },
  },
  {
    name: 'Map: open project → all projects',
    start: MAP,
    openClouds: 0,
    ready: onMap,
    async cycle(page) {
      await go(page, '/')
      await onMap(page)
      await go(page, MAP)
      await onMap(page)
      await page.getByRole('tab', { name: /Sites/ }).click()
      await page.getByRole('tab', { name: /Tiles/ }).click()
    },
  },
  {
    name: 'Export viewer → exports list',
    start: '/?view=exports',
    openClouds: 0,
    ready: onMap,
    async cycle(page) {
      await go(page, `/exports/${ids.export}`)
      await expect(page.locator('.export-viewer canvas')).toBeVisible({ timeout: 60_000 })
      await waitUntilSettled(page, 1500)
      await go(page, '/?view=exports')
      await onMap(page)
    },
  },
]

interface Result {
  name: string
  openClouds: number
  samples: Sample[]
}

test('memory leaks: repeated round trips in one page', async ({ browser }) => {
  const results: Result[] = []
  for (const scenario of selectByName('BENCH_SCENARIO', SCENARIOS)) {
    const context = await browser.newContext()
    await logIn(context)
    const page = await context.newPage()
    await installProbes(page, undefined, { frames: false })
    await trackContexts(page)
    const warnings: string[] = []
    page.on('console', (message) => {
      if (/too many active webgl contexts/i.test(message.text())) warnings.push(message.text())
    })
    page.on('pageerror', (error) => warnings.push(`page error: ${error.message}`))
    const session = await context.newCDPSession(page)
    await page.goto(scenario.start)
    await scenario.ready(page)

    const samples: Sample[] = [await sample(page, session)]
    for (let cycle = 0; cycle < CYCLES; cycle++) {
      await scenario.cycle(page)
      const now = await sample(page, session)
      samples.push(now)
      console.log(
        `${scenario.name} ${cycle + 1}/${CYCLES}: ${round(now.heapMB, 1)} MB heap, ` +
          `${now.nodes} DOM nodes, ${now.listeners} listeners, ${now.potreeNodes} octree nodes ` +
          `of ${now.clouds} clouds (${round(now.pointBuffersMB, 1)} MB), ${now.webgl} WebGL contexts`,
      )
    }
    expect.soft(warnings, `${scenario.name}: console`).toEqual([])
    results.push({ name: scenario.name, openClouds: scenario.openClouds, samples })
    await context.close()
  }

  const path = await saveResults('leaks', { cycles: CYCLES, results })
  console.log(`\nRaw results: ${path}\n`)
  const trend = (samples: Sample[], key: keyof Sample) =>
    samples[samples.length - 1]![key] - samples[WARMUP]![key]
  console.log(
    markdownTable(
      [
        'Round trip',
        'Heap at start (MB)',
        `Heap after cycle ${WARMUP} → ${CYCLES} (MB)`,
        'Heap growth (MB)',
        'DOM nodes growth',
        'Listeners growth',
        'Octree nodes / buffers at the end',
        'Live WebGL contexts at the end',
      ],
      results.map(({ name, samples }) => {
        const last = samples[samples.length - 1]!
        return [
          name,
          round(samples[0]!.heapMB, 1),
          `${round(samples[WARMUP]!.heapMB, 1)} → ${round(last.heapMB, 1)}`,
          round(trend(samples, 'heapMB'), 1),
          trend(samples, 'nodes'),
          trend(samples, 'listeners'),
          `${last.potreeNodes} / ${round(last.pointBuffersMB, 1)}`,
          last.webgl,
        ]
      }),
    ),
  )

  for (const { name, openClouds, samples } of results) {
    // Nothing of a closed viewer stays in Potree's cache, after any cycle. The node count
    // itself may grow in 3D: those are more nodes of the site that is open.
    const kept = samples.map(({ clouds }) => clouds)
    expect.soft(kept, `${name}: point clouds with loaded nodes`).toEqual(kept.map(() => openClouds))
    if (openClouds === 0) {
      const none = samples.map(() => 0)
      expect
        .soft(
          samples.map((s) => s.potreeNodes),
          `${name}: octree nodes left after closing`,
        )
        .toEqual(none)
      expect
        .soft(
          samples.map((s) => s.pointBuffersMB),
          `${name}: point buffers left after closing (MB)`,
        )
        .toEqual(none)
    }
    expect.soft(trend(samples, 'heapMB'), `${name}: heap growth`).toBeLessThan(MAX_HEAP_GROWTH_MB)
    expect.soft(trend(samples, 'nodes'), `${name}: DOM node growth`).toBeLessThan(MAX_NODE_GROWTH)
    expect
      .soft(trend(samples, 'listeners'), `${name}: listener growth`)
      .toBeLessThan(MAX_LISTENER_GROWTH)
    // No more contexts than after the first round trip: Potree keeps one probe context for
    // the page's life (its `Features` check), plus the viewer on screen.
    expect
      .soft(samples[samples.length - 1]!.webgl, `${name}: live WebGL contexts`)
      .toBeLessThanOrEqual(samples[1]!.webgl)
  }
})
