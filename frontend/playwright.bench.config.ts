import { defineConfig, devices } from '@playwright/test'

// Benchmarks run against a real, already running stack (see docs/benchmarks.md), not
// the mocked e2e setup: they measure PotreeConverter output, the network and the GPU.
const BASE_URL = process.env.BENCH_BASE_URL ?? 'http://127.0.0.1:5173'

export default defineConfig({
  testDir: './bench',
  testMatch: '*.bench.ts',
  // One browser at a time, so runs do not compete for the CPU and GPU.
  workers: 1,
  fullyParallel: false,
  retries: 0,
  // Converting a large tile on first use can take many minutes.
  timeout: 60 * 60 * 1000,
  reporter: 'list',
  use: {
    baseURL: BASE_URL,
    viewport: { width: 1600, height: 900 },
    trace: 'off',
  },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        viewport: { width: 1600, height: 900 },
        // BENCH_HEADED=1 shows the window (real compositor and vsync).
        headless: !process.env.BENCH_HEADED,
        launchOptions: {
          // `--enable-precise-memory-info` makes performance.memory exact instead of
          // bucketed; the heap numbers come from the DevTools protocol either way.
          args: ['--enable-precise-memory-info', '--ignore-gpu-blocklist'],
        },
      },
    },
  ],
})
