import { expect, test, type Page } from '@playwright/test'

import { EMPTY_SITE, PROJECT_ID, READY_SITE, fakeBackend, type FakeBackend } from './fakeBackend'

const sitePage = (site: string) => `/projects/${PROJECT_ID}/sites/${site}`

/** Waits until Potree has loaded the fixture octree. */
async function loaded(page: Page, backend: FakeBackend): Promise<void> {
  await expect(page.locator('.editor-stage canvas')).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole('region', { name: 'Metadata' })).toContainText('Flat-rock.laz')
  await expect.poll(() => backend.octreeFiles).toContain('octree.bin')
}

test('a ready site opens in 3D with its sites and details', async ({ page }) => {
  const backend = await fakeBackend(page)
  await page.goto(sitePage(READY_SITE))
  await loaded(page, backend)

  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Flat rock')
  const sites = page.getByRole('navigation', { name: 'Sites of this project' })
  await expect(sites.getByRole('link')).toHaveText([/Flat rock/, /Muriwai beach/])
  await expect(page.getByRole('region', { name: 'Site' })).toContainText('6,028,945')
  expect(backend.unknown).toEqual([])
})

test('an editor rebuilds only after Edit, and B changes the background', async ({ page }) => {
  const backend = await fakeBackend(page)
  await page.goto(sitePage(READY_SITE))
  await loaded(page, backend)

  const rebuild = page.getByRole('button', { name: 'Rebuild' })
  await expect(rebuild).toBeDisabled()
  await expect(rebuild).toHaveAttribute('title', 'Press Edit to change this site')

  await page.getByTestId('edit-project').click()
  await expect(rebuild).toBeEnabled()
  expect(backend.writes).toContain(`POST /api/projects/${PROJECT_ID}/lock`)

  const background = page.getByTestId('background-toggle')
  await expect(background).toHaveAttribute('title', /Dark gradient/)
  await page.locator('.editor-stage canvas').click()
  await page.keyboard.press('b')
  await expect(background).not.toHaveAttribute('title', /Dark gradient/)
})

test('a viewer looks around without editing controls', async ({ page }) => {
  const backend = await fakeBackend(page, { user: 'vic' })
  await page.goto(sitePage(READY_SITE))
  await loaded(page, backend)

  await expect(page.getByTestId('readonly-badge')).toHaveText(/Viewer/)
  await expect(page.getByTestId('edit-project')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Rebuild' })).toHaveCount(0)
})

test('a site without data says so and offers Build only while editing', async ({ page }) => {
  await fakeBackend(page)
  await page.goto(sitePage(EMPTY_SITE))

  const stage = page.locator('[data-state="empty"]')
  await expect(stage).toContainText('No 3D data yet')
  await expect(page.locator('.editor-stage canvas')).toHaveCount(0)
  await page.getByTestId('edit-project').click()
  await expect(stage.getByRole('button', { name: 'Build' })).toBeEnabled()
})

test('Build makes the 3D view of an empty site', async ({ page }) => {
  const backend = await fakeBackend(page)
  await page.goto(sitePage(EMPTY_SITE))

  await page.getByTestId('edit-project').click()
  await page.locator('[data-state="empty"]').getByRole('button', { name: 'Build' }).click()
  await expect(page.locator('.editor-stage canvas')).toBeVisible({ timeout: 30_000 })
  expect(backend.writes).toContain(`POST /api/sites/${EMPTY_SITE}/build`)
  await expect.poll(() => backend.octreeFiles).toContain('octree.bin')
})
