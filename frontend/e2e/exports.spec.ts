import { expect, test } from '@playwright/test'

import { PROJECT_ID, fakeBackend } from './fakeBackend'

test('a project export list is viewable and ready exports can be selected for a ZIP', async ({
  page,
}) => {
  const backend = await fakeBackend(page)
  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.goto(`/?project=${PROJECT_ID}&tab=exports`)

  await expect(page.getByRole('tab', { name: 'Exports' })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByText('Flat_rock_exp_flat_laz.laz')).toBeVisible()
  await expect(page.getByText('2 exports')).toBeVisible()
  await page.getByLabel('Select Flat_rock_exp_flat_laz.laz').check()
  await page.getByLabel('Select Flat_rock_exp_flat_las.las').check()
  await expect(page.getByRole('link', { name: 'Download 2 as ZIP' })).toHaveAttribute(
    'href',
    /\/api\/exports\/archive\?ids=/,
  )

  await page.screenshot({ path: test.info().outputPath('exports-panel.png'), fullPage: true })
  expect(backend.unknown).toEqual([])
})
