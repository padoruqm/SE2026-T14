import { test } from '@playwright/test'

import { ensureDataset, readDatasetSpecs, type BenchDataset } from './datasets'
import {
  describeMachine,
  heapAfterGc,
  idleFps,
  installProbes,
  orbitFps,
  timeToFirstPoints,
  waitUntilSettled,
  type HeapUsage,
  type LoadState,
  type Machine,
} from './metrics'
import { markdownTable, millions, round, saveResults } from './report'

// R12 (#118): load each benchmark dataset in a fresh browser page and record time to
// first points, time until loading settles, FPS and JS heap. See docs/benchmarks.md.

const RUNS = Number(process.env.BENCH_RUNS ?? 3)

interface Run {
  firstPointsMs: number
  settledMs: number
  loaded: LoadState
  idleFps: number
  orbitFps: number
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
    const runs: Run[] = []

    for (let run = 0; run < RUNS; run++) {
      // A new context each run: no warm HTTP cache, no state left from the last run.
      const context = await browser.newContext()
      const page = await context.newPage()
      await installProbes(page)
      const session = await context.newCDPSession(page)

      await page.goto(`/viewer/${dataset.id}`)
      const firstPointsMs = await timeToFirstPoints(page)
      const { settledAt, state } = await waitUntilSettled(page)
      const heap = await heapAfterGc(session)
      const still = await idleFps(page)
      const orbit = await orbitFps(page)
      machine ??= await describeMachine(page)

      runs.push({
        firstPointsMs,
        settledMs: settledAt,
        loaded: state,
        idleFps: still,
        orbitFps: orbit,
        heap,
      })
      console.log(
        `${dataset.name} run ${run + 1}/${RUNS}: first points ${round(firstPointsMs)} ms, ` +
          `settled ${round(settledAt)} ms, ${millions(state.points)} pts in ${state.nodes} nodes, ` +
          `idle ${round(still, 1)} fps, orbit ${round(orbit, 1)} fps, heap ${round(heap.usedMB, 1)} MB, ` +
          `point buffers ${round(state.pointBuffersMB, 1)} MB`,
      )
      await context.close()
    }
    results.push({ dataset, runs })
  }

  const path = await saveResults('load', { machine, runs: RUNS, results })
  const rows = results.map(({ dataset, runs }) => [
    dataset.name,
    millions(dataset.pointCount),
    round(median(runs.map((r) => r.firstPointsMs))),
    round(median(runs.map((r) => r.settledMs))),
    millions(median(runs.map((r) => r.loaded.points))),
    round(median(runs.map((r) => r.idleFps)), 1),
    round(median(runs.map((r) => r.orbitFps)), 1),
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
        'Idle FPS',
        'Orbit FPS',
        'JS heap (MB)',
        'Point buffers (MB)',
      ],
      rows,
    ),
  )
})
