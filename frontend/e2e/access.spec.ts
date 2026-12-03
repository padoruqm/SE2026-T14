import { expect, test } from '@playwright/test'

import { fakeBackend, signIn } from './fakeBackend'

test('signing in returns to the page that was asked for', async ({ page }) => {
  await fakeBackend(page, { user: null })
  await page.goto('/viewer/pc_gone')
  await expect(page).toHaveURL(/\/login\?next=/)

  await page.getByLabel('Username').fill('erin')
  await page.getByLabel('Password').fill('wrong')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toContainText('Wrong username or password.')

  await signIn(page, 'erin')
  await expect(page).toHaveURL('/viewer/pc_gone')
  await expect(page.getByRole('banner')).toContainText('erin')
})

test('logging out returns to the login page', async ({ page }) => {
  const backend = await fakeBackend(page)
  await page.goto('/upload')
  await page.getByRole('button', { name: 'Log out' }).click()
  await expect(page).toHaveURL(/\/login/)
  expect(backend.writes).toContain('POST /api/auth/logout')
})

test('an ended session sends the person back to the login page', async ({ page }) => {
  const backend = await fakeBackend(page)
  await page.goto('/upload')
  await expect(page.getByRole('button', { name: 'Log out' })).toBeVisible()

  backend.signOut()
  // The next API call meets the 401: here an upload.
  await page.getByLabel('Point cloud file (.las, .laz)').setInputFiles({
    name: 'survey.las',
    mimeType: 'application/octet-stream',
    buffer: Buffer.from('LASF-placeholder'),
  })
  await page.getByRole('button', { name: 'Upload' }).click()
  await expect(page).toHaveURL(/\/login\?next=(%2F|\/)upload&ended=1/)
})
