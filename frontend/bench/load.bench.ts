import { expect, test } from '@playwright/test'

import { ensureDataset, envCount, logIn, readDatasetSpecs, type BenchDataset } from './datasets'
import {
  checkGlMode,
  describeMachine,
  heapAfterGc,
  idleFps,
  installProbes,
  orbitFps,
  timeToFirstPoints,
  waitUntilSettled,
  zoomIn,
  type FrameStats,
  type HeapUsage,
  type LoadState,
  type Machine,
} from './metrics'
import { markdownTable, millions, round, saveResults } from './report'

// R12 (#118): load each benchmark dataset in a fresh browser page and record time to
// first points, time until loading settles, FPS and JS heap. See docs/benchmarks.md.

const RUNS = envCount('BENCH_RUNS', 3, 1)
const POINT_BUDGET = process.env.BENCH_POINT_BUDGET
  ? Number(process.env.BENCH_POINT_BUDGET)
  : undefined
/** Mouse-wheel steps towards the centre after the first settle, so more of the budget fills. */
const ZOOM_STEPS = Number(process.env.BENCH_ZOOM ?? 0)

interface Run {
  firstPointsMs: number
  settledMs: number
  loaded: LoadState
  idle: FrameStats
  orbit: FrameStats
  heap: HeapUsage
}

interface DatasetResult {
  dataset: BenchDataset
  runs: Run[]
}

const median = (values: number[]) => {
  const sorted = [...values].sort((a, b) => a - b)
  const middle = Math.floor(sorted.length / 2)
  return sorted.length % 2 ? sorted[middle]! : (sorted[middle - 1]! + sorted[middle]!) / 2
}

test('load benchmark', async ({ browser }) => {
  const results: DatasetResult[] = []
  let machine: Machine | null = null

  for (const spec of await readDatasetSpecs()) {
    const dataset = await ensureDataset(spec)
    if (!dataset.viewerPath) {
      console.log(`${dataset.name}: skipped, only sites open in 3D now (give a "site" spec)`)
      continue
    }
    const runs: Run[] = []

    for (let run = 0; run < RUNS; run++) {
      // A new context each run: no warm HTTP cache, no state left from the last run.
      const context = await browser.newContext()
      await logIn(context)
      const page = await context.newPage()
      await installProbes(page, POINT_BUDGET)
      const session = await context.newCDPSession(page)

      await page.goto(dataset.viewerPath)
      const firstPointsMs = await timeToFirstPoints(page)
      const { settledAt, state: initial } = await waitUntilSettled(page)
      const state = ZOOM_STEPS ? await zoomIn(page, ZOOM_STEPS) : initial
      const heap = await heapAfterGc(session)
      const still = await idleFps(page)
      const orbit = await orbitFps(page)
      if (!machine) {
        machine = await describeMachine(page)
        checkGlMode(machine)
      }

      runs.push({
        firstPointsMs,
        settledMs: settledAt,
        loaded: state,
        idle: still,
        orbit,
        heap,
      })
      console.log(
        `${dataset.name} run ${run + 1}/${RUNS}: first points ${round(firstPointsMs)} ms, ` +
          `settled ${round(settledAt)} ms, ${millions(state.points)} pts in ${state.nodes} nodes, ` +
          `${millions(state.visiblePoints)} visible, ` +
          `idle ${round(still.fps, 1)} fps, orbit ${round(orbit.fps, 1)} fps ` +
          `(p95 ${round(orbit.p95FrameMs, 1)} ms, max ${round(orbit.maxFrameMs)} ms), ` +
          `heap ${round(heap.usedMB, 1)} MB, ` +
          `point buffers ${round(state.pointBuffersMB, 1)} MB`,
      )
      await context.close()
    }
    results.push({ dataset, runs })
  }

  expect(results, 'no dataset was measured: only "site" specs open in 3D').not.toEqual([])

  const path = await saveResults('load', { machine, runs: RUNS, results })
  const rows = results.map(({ dataset, runs }) => [
    dataset.name,
    millions(dataset.pointCount),
    round(median(runs.map((r) => r.firstPointsMs))),
    round(median(runs.map((r) => r.settledMs))),
    millions(median(runs.map((r) => r.loaded.points))),
    millions(median(runs.map((r) => r.loaded.visiblePoints))),
    round(median(runs.map((r) => r.idle.fps)), 1),
    round(median(runs.map((r) => r.orbit.fps)), 1),
    round(median(runs.map((r) => r.orbit.p95FrameMs)), 1),
    round(median(runs.map((r) => r.heap.usedMB)), 1),
    round(median(runs.map((r) => r.loaded.pointBuffersMB)), 1),
  ])
  console.log(
    `\nMachine: ${JSON.stringify(machine)}\nMedian of ${RUNS} runs. Raw results: ${path}\n`,
  )
  console.log(
    markdownTable(
      [
        'Dataset',
        'Points',
        'First points (ms)',
        'Settled (ms)',
        'Points loaded',
        'Points visible',
        'Idle FPS',
        'Orbit FPS',
        'Orbit p95 frame (ms)',
        'JS heap (MB)',
        'Point buffers (MB)',
      ],
      rows,
    ),
  )
  const prepared = results.filter(({ dataset }) => dataset.preparation)
  if (prepared.length) {
    console.log(
      `\n${markdownTable(
        ['Dataset', 'Input (MB)', 'Points', 'Job', 'Upload (s)', 'Convert or build (s)'],
        prepared.map(({ dataset }) => [
          dataset.name,
          round((dataset.fileBytes ?? 0) / 1024 ** 2, 1),
          millions(dataset.pointCount),
          dataset.preparation!.kind,
          round(dataset.preparation!.uploadMs / 1000, 1),
          round(dataset.preparation!.processMs / 1000, 1),
        ]),
      )}`,
    )
  }
})
