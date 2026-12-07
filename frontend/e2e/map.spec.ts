import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'

import { expect, test } from '@playwright/test'

import { FIRST_TILE, PROJECT_ID, PROJECT_NAME, TILE_COUNT, fakeBackend } from './fakeBackend'

const TOOLS = ['Add tiles']

test('the map shows the project and its tiles', async ({ page }) => {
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
  await expect(page.getByRole('button', { name: 'Add tiles', exact: true })).toBeDisabled()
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
