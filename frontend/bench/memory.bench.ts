import { expect, test, type Page } from '@playwright/test'

import { ensureDataset, readDatasetSpecs } from './datasets'
import {
  describeMachine,
  heapAfterGc,
  installProbes,
  loadState,
  waitUntilSettled,
  type LoadState,
} from './metrics'
import { markdownTable, millions, round, saveResults } from './report'

// R13 (#119): open and close the largest benchmark dataset repeatedly in one page and
// check that memory does not grow without bound. See docs/benchmarks.md.

const CYCLES = Number(process.env.BENCH_CYCLES ?? 10)
/** Allowed growth of the closed-state JS heap from the first to the last cycle. */
const MAX_HEAP_GROWTH_MB = Number(process.env.BENCH_MAX_HEAP_GROWTH_MB ?? 10)

interface Sample {
  heapMB: number
  state: LoadState
}

interface Cycle {
  open: Sample
  closed: Sample
}

/** Navigate inside the single-page app, so the page (and any leak) survives. */
async function spaNavigate(page: Page, path: string): Promise<void> {
  await page.evaluate((target) => {
    history.pushState({}, '', target)
    dispatchEvent(new PopStateEvent('popstate'))
  }, path)
  await page.waitForURL(`**${path}`)
}

test('memory: repeated open and close', async ({ page, context }) => {
  // The largest dataset by point count.
  const datasets = await Promise.all((await readDatasetSpecs()).map(ensureDataset))
  const dataset = datasets.reduce((a, b) => ((b.pointCount ?? 0) > (a.pointCount ?? 0) ? b : a))

  await installProbes(page)
  const session = await context.newCDPSession(page)
  await page.goto('/upload')
  const baseline: Sample = {
    heapMB: (await heapAfterGc(session)).usedMB,
    state: await loadState(page),
  }

  const cycles: Cycle[] = []
  for (let cycle = 0; cycle < CYCLES; cycle++) {
    await spaNavigate(page, `/viewer/${dataset.id}`)
    await expect(page.locator('canvas').first()).toBeVisible()
    const { state: openState } = await waitUntilSettled(page)
    const open = { heapMB: (await heapAfterGc(session)).usedMB, state: openState }

    await spaNavigate(page, '/upload')
    await expect(page.locator('canvas')).toHaveCount(0)
    // Give work still in flight (range requests, decodes) time to finish.
    await page.waitForTimeout(1000)
    const closed = { heapMB: (await heapAfterGc(session)).usedMB, state: await loadState(page) }

    cycles.push({ open, closed })
    console.log(
      `cycle ${cycle + 1}/${CYCLES}: open ${round(open.heapMB, 1)} MB heap, ` +
        `${open.state.nodes} nodes, ${round(open.state.pointBuffersMB, 1)} MB buffers | ` +
        `closed ${round(closed.heapMB, 1)} MB heap, ${closed.state.nodes} nodes, ` +
        `${round(closed.state.pointBuffersMB, 1)} MB buffers`,
    )
  }

  const machine = await describeMachine(page)
  const path = await saveResults('memory', { machine, dataset, baseline, cycles })
  console.log(`\nDataset: ${dataset.name} (${millions(dataset.pointCount)} points)`)
  console.log(`Baseline on /upload: ${round(baseline.heapMB, 1)} MB heap. Raw results: ${path}\n`)
  console.log(
    markdownTable(
      [
        'Cycle',
        'Open: heap (MB)',
        'Open: nodes',
        'Open: buffers (MB)',
        'Closed: heap (MB)',
        'Closed: nodes',
        'Closed: buffers (MB)',
      ],
      cycles.map(({ open, closed }, index) => [
        index + 1,
        round(open.heapMB, 1),
        open.state.nodes,
        round(open.state.pointBuffersMB, 1),
        round(closed.heapMB, 1),
        closed.state.nodes,
        round(closed.state.pointBuffersMB, 1),
      ]),
    ),
  )

  const first = cycles[0]!.closed
  const last = cycles.at(-1)!.closed
  expect(last.heapMB - first.heapMB, 'JS heap growth after closing').toBeLessThan(
    MAX_HEAP_GROWTH_MB,
  )
  // A closed viewer must not keep decoded points alive.
  expect(last.state.nodes, 'octree nodes still loaded after closing').toBe(0)
  expect(last.state.pointBuffersMB, 'point buffers still held after closing').toBe(0)
})
