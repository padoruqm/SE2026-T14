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
  await expect(page.getByRole('button', { name: 'Download ZIP (0)' })).toBeDisabled()
  await page.getByLabel('Select ready').check()
  await expect(page.getByRole('button', { name: 'Download ZIP (2)' })).toBeEnabled()

  await page.screenshot({ path: test.info().outputPath('exports-panel.png'), fullPage: true })
  expect(backend.unknown).toEqual([])
})
