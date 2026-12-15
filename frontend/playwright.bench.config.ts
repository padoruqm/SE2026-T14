import { defineConfig, devices } from '@playwright/test'

// Benchmarks run against a real, already running stack (see docs/benchmarks.md), not
// the mocked e2e setup: they measure PotreeConverter output, the network and the GPU.
const BASE_URL = process.env.BENCH_BASE_URL ?? 'http://127.0.0.1:5173'

// BENCH_GL picks the WebGL backend; the WebGL renderer string is recorded with the results.
// - software: SwiftShader, what a CI runner without a GPU gets (and headless Chromium's
//   default on Linux).
// - gpu: ANGLE on Vulkan, which gives headless Chromium the real GPU on Linux.
// - native: no flags; headed (BENCH_HEADED=1) this is ANGLE on the desktop's OpenGL driver.
const GL_ARGS: Record<string, string[]> = {
  software: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
  gpu: ['--use-angle=vulkan', '--enable-features=Vulkan', '--enable-gpu'],
  native: [],
}
const GL_MODE = process.env.BENCH_GL ?? 'software'
if (!GL_ARGS[GL_MODE]) throw new Error(`BENCH_GL must be one of ${Object.keys(GL_ARGS)}`)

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
          args: ['--enable-precise-memory-info', '--ignore-gpu-blocklist', ...GL_ARGS[GL_MODE]!],
        },
      },
    },
  ],
})
