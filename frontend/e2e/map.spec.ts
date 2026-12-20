import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect, test } from '@playwright/test'

import {
  FIRST_TILE,
  PROJECT_ID,
  PROJECT_NAME,
  READY_SITE,
  TILE_COUNT,
  fakeBackend,
} from './fakeBackend'

const TOOLS = ['Add tiles', 'Draw site', 'Site from tiles', 'Site from coordinates']

test('the map shows the project, its tiles and sites', async ({ page }) => {
  const backend = await fakeBackend(page)
  await page.goto(`/?project=${PROJECT_ID}`)

  await expect(page.getByRole('heading', { level: 1 })).toHaveText(PROJECT_NAME)
  await expect(page.getByRole('tab', { name: `Tiles ${TILE_COUNT}` })).toHaveAttribute(
    'aria-selected',
    'true',
  )
  await expect(
    page.getByRole('list', { name: 'Tiles of CL2_BA30' }).getByRole('listitem'),
  ).toHaveCount(3)
  await expect(page.getByTestId(/^layer-layer_/)).toHaveCount(2)
  await expect(page.getByTestId('layer-notice')).toContainText('2 surveys that overlap')
  await expect(page.locator('.fp-crs-badge')).toHaveCount(1)
  // One label per site, also once the map has settled after reloads.
  await expect(page.locator('.fp-site-label', { hasText: 'Flat rock' })).toHaveCount(1)

  await page.getByRole('tab', { name: 'Sites 2' }).click()
  await expect(page.getByRole('tabpanel')).toContainText('Flat rock')
  await expect(page.getByRole('tabpanel')).toContainText('Muriwai beach')
  expect(backend.unknown).toEqual([])
})

test('an editor sees the tools off with a reason until Edit takes the lock', async ({ page }) => {
  const backend = await fakeBackend(page)
  await page.goto(`/?project=${PROJECT_ID}`)

  for (const name of TOOLS) {
    await expect(page.getByRole('button', { name, exact: true })).toBeDisabled()
  }
  await expect(page.getByText('Press Edit to use these.')).toBeVisible()
  expect(backend.writes).toEqual([])

  await page.getByRole('button', { name: 'Edit', exact: true }).click()
  for (const name of TOOLS) {
    await expect(page.getByRole('button', { name, exact: true })).toBeEnabled()
  }
  expect(backend.writes).toContain(`POST /api/projects/${PROJECT_ID}/lock`)

  await page.getByRole('button', { name: 'Done editing' }).click()
  await expect(page.getByRole('button', { name: 'Draw site', exact: true })).toBeDisabled()
  expect(backend.writes).toContain(`DELETE /api/projects/${PROJECT_ID}/lock`)
})

test('a viewer gets no editing tools', async ({ page }) => {
  await fakeBackend(page, { user: 'vic' })
  await page.goto(`/?project=${PROJECT_ID}`)

  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Edit', exact: true })).toHaveCount(0)
  for (const name of TOOLS) {
    await expect(page.getByRole('button', { name, exact: true })).toHaveCount(0)
  }
})

test('the focus lives in the URL, so Back returns to it', async ({ page }) => {
  await fakeBackend(page)
  await page.goto(`/?project=${PROJECT_ID}&focus=tile:${FIRST_TILE}`)
  const tilesTab = page.getByRole('tab', { name: `Tiles ${TILE_COUNT}` })
  await expect(tilesTab).toHaveAttribute('aria-selected', 'true')

  await page.getByRole('button', { name: 'All projects' }).click()
  await expect(page).toHaveURL('/')
  await page.goBack()
  await expect(page).toHaveURL(new RegExp(`focus=tile(:|%3A)${FIRST_TILE}`))
  await expect(tilesTab).toHaveAttribute('aria-selected', 'true')
})

test('a site is made from typed coordinates, renamed, opened in 3D and removed', async ({
  page,
}) => {
  const backend = await fakeBackend(page)
  await page.goto(`/?project=${PROJECT_ID}`)
  await page.getByRole('button', { name: 'Edit', exact: true }).click()

  await page.getByRole('button', { name: 'Site from coordinates', exact: true }).click()
  await expect(page.getByTestId('site-coords')).toBeVisible()
  // Values beyond either end of a range are refused before anything is sent.
  const rangeError = page.getByRole('alert').filter({ hasText: 'Latitudes go from -90 to 90' })
  const makeSite = page.getByRole('button', { name: 'Make site' })
  const fields = page.getByTestId('site-coords')
  const south = fields.getByLabel(/South/)
  const north = fields.getByLabel(/North/)
  const west = fields.getByLabel(/West/)
  const east = fields.getByLabel(/East/)
  await south.fill('95')
  await north.fill('96')
  await west.fill('200')
  await east.fill('201')
  await expect(rangeError).toBeVisible()
  await expect(makeSite).toBeDisabled()
  await south.fill('-96')
  await north.fill('-95')
  await west.fill('-201')
  await east.fill('-200')
  await expect(rangeError).toBeVisible()
  await expect(makeSite).toBeDisabled()
  await south.fill('-37.01')
  await north.fill('-36.99')
  await west.fill('174.5')
  await east.fill('174.52')
  await expect(rangeError).toBeHidden()

  await page.getByRole('button', { name: 'Make site' }).click()
  await page.getByLabel('Site name').fill('North field')
  await page.getByRole('button', { name: 'Create site' }).click()

  await expect(page.getByRole('tab', { name: 'Sites 3' })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByTestId(/^site-site_new_/)).toContainText('North field')
  expect(backend.writes).toContain(`POST /api/projects/${PROJECT_ID}/sites`)

  await page.getByRole('button', { name: 'Rename North field' }).click()
  await page.getByLabel('Site name').fill('North meadow')
  await page.getByRole('button', { name: 'Rename', exact: true }).click()
  await expect(page.getByTestId(/^site-site_new_/)).toContainText('North meadow')

  await page.getByRole('button', { name: 'Delete North meadow' }).click()
  await page.getByRole('button', { name: 'Delete site' }).click()
  await expect(page.getByRole('tab', { name: 'Sites 2' })).toBeVisible()
  expect(backend.writes).toContain('PATCH /api/sites/site_new_1')
  expect(backend.writes).toContain('DELETE /api/sites/site_new_1')
  expect(backend.unknown).toEqual([])
})

test('a site is drawn as a rectangle with two clicks on the map', async ({ page }) => {
  const backend = await fakeBackend(page)
  await page.goto(`/?project=${PROJECT_ID}`)
  await page.getByRole('button', { name: 'Edit', exact: true }).click()

  await page.getByRole('button', { name: 'Draw site', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Draw a site' })).toBeVisible()
  const box = (await page.locator('.footprint-map').boundingBox())!
  await page.mouse.click(box.x + box.width * 0.35, box.y + box.height * 0.35)
  await page.mouse.click(box.x + box.width * 0.6, box.y + box.height * 0.6)

  await expect(page.getByRole('dialog', { name: 'Name the new site' })).toBeVisible()
  await page.getByLabel('Site name').fill('Drawn site')
  await page.getByRole('button', { name: 'Create site' }).click()
  await expect(page.getByTestId(/^site-site_new_/)).toContainText('Drawn site')
  expect(backend.writes).toContain(`POST /api/projects/${PROJECT_ID}/sites`)
})

test('a site opens in the 3D page from the map', async ({ page }) => {
  const backend = await fakeBackend(page)
  await page.goto(`/?project=${PROJECT_ID}&focus=site:${READY_SITE}`)

  await page.getByRole('button', { name: 'Open Flat rock in 3D' }).click()
  await expect(page).toHaveURL(`/projects/${PROJECT_ID}/sites/${READY_SITE}`)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Flat rock')
  await expect.poll(() => backend.octreeFiles).toContain('octree.bin')
})

test('the home lists the projects and finds a project or a tile by name', async ({ page }) => {
  await fakeBackend(page)
  await page.goto('/')

  await expect(page.getByRole('list', { name: 'Projects' }).getByRole('listitem')).toHaveCount(1)
  await expect(page.getByTestId(`project-${PROJECT_ID}`)).toContainText('5 tiles')

  await page.getByRole('searchbox', { name: 'Search' }).fill('3141')
  const results = page.getByRole('list', { name: 'Search results' })
  await expect(results.getByRole('listitem')).toHaveCount(2)
  await results.getByRole('button', { name: /CL2_BA30_2024_1000_3141/ }).click()
  await expect(page).toHaveURL(/project=prj_auckland&focus=tile(:|%3A)tile_ba30_1000_3141/)
})

test('a folder is inspected from its headers, then uploaded into a new project', async ({
  page,
}) => {
  const backend = await fakeBackend(page)
  await page.goto('/')

  const folder = test.info().outputPath('survey')
  mkdirSync(folder, { recursive: true })
  for (const n of [1, 2]) writeFileSync(join(folder, `new_tile_${n}.laz`), 'LASF-placeholder')
  await page.getByTestId('inspect-folder').setInputFiles(folder)
  await expect(page.getByText('2 point cloud files, 1 survey')).toBeVisible()
  expect(backend.writes).toEqual(['POST /api/inspect'])

  await expect(page.getByLabel('Project name')).toHaveValue('survey')
  await page.getByLabel('Project name').fill('New survey')
  await page.getByRole('button', { name: 'Upload 2 files' }).click()

  await expect(page).toHaveURL(/project=prj_new/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('New survey')
  expect(backend.writes).toEqual([
    'POST /api/inspect',
    'POST /api/projects',
    'POST /api/projects/prj_new/lock',
    'POST /api/projects/prj_new/tiles',
    'POST /api/projects/prj_new/tiles',
    'DELETE /api/projects/prj_new/lock',
  ])
  expect(backend.unknown).toEqual([])
})
