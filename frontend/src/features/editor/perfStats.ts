export interface FpsMeter {
  /** Record one rendered frame at `now` (milliseconds). */
  tick(now: number): void
  /** Frames per second over the last window; 0 until two frames have been seen. */
  fps(): number
  reset(): void
}

/** A rolling frame rate: the frames of the last `windowMs`, so it follows slowdowns quickly. */
export function createFpsMeter(windowMs = 1000): FpsMeter {
  let frames: number[] = []
  return {
    tick(now) {
      frames.push(now)
      const first = frames.findIndex((time) => now - time <= windowMs)
      if (first > 0) frames = frames.slice(first)
    },
    fps() {
      const span = (frames[frames.length - 1] ?? 0) - (frames[0] ?? 0)
      return frames.length < 2 || span <= 0 ? 0 : ((frames.length - 1) * 1000) / span
    },
    reset() {
      frames = []
    },
  }
}

export interface HeapUsage {
  usedBytes: number
  limitBytes: number
}

interface PerformanceWithMemory {
  memory?: { usedJSHeapSize: number; jsHeapSizeLimit: number }
}

/** Chromium only; other browsers do not offer `performance.memory`, so this is `null` there. */
export function readHeap(perf: object = performance): HeapUsage | null {
  const memory = (perf as PerformanceWithMemory).memory
  if (!memory || !Number.isFinite(memory.usedJSHeapSize)) return null
  return { usedBytes: memory.usedJSHeapSize, limitBytes: memory.jsHeapSizeLimit }
}

const MB = 1024 * 1024

export function formatHeap(heap: HeapUsage | null): string {
  if (!heap) return 'n/a'
  return `${Math.round(heap.usedBytes / MB)} / ${Math.round(heap.limitBytes / MB)} MB`
}

export function formatPoints(count: number): string {
  return Math.round(count).toLocaleString('en-US')
}

export function formatFps(fps: number): string {
  return fps > 0 ? fps.toFixed(fps < 10 ? 1 : 0) : '-'
}

/** How full the point budget is, from 0 to 1; a budget of zero counts as empty. */
export function budgetFill(visible: number, budget: number): number {
  return budget > 0 ? Math.min(1, visible / budget) : 0
}
