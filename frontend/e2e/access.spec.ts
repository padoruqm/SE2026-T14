import { expect, test } from '@playwright/test'

import { PROJECT_ID, PROJECT_NAME, fakeBackend, signIn } from './fakeBackend'

test('signing in returns to the page that was asked for', async ({ page }) => {
  await fakeBackend(page, { user: null })
  await page.goto(`/?project=${PROJECT_ID}`)
  await expect(page).toHaveURL(/\/login\?next=/)

  await page.getByLabel('Username').fill('erin')
  await page.getByLabel('Password').fill('wrong')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toContainText('Wrong username or password.')

  await signIn(page, 'erin')
  await expect(page).toHaveURL(`/?project=${PROJECT_ID}`)
  await expect(page.getByRole('banner')).toContainText('erin')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(PROJECT_NAME)
})

test('logging out returns to the login page', async ({ page }) => {
  const backend = await fakeBackend(page)
  await page.goto('/')
  await page.getByRole('button', { name: 'Log out' }).click()
  await expect(page).toHaveURL(/\/login/)
  expect(backend.writes).toContain('POST /api/auth/logout')
})

test('an ended session sends the person back to the login page', async ({ page }) => {
  const backend = await fakeBackend(page)
  await page.goto(`/?project=${PROJECT_ID}`)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(PROJECT_NAME)

  backend.signOut()
  // The next API call meets the 401: here taking the editing lock.
  await page.getByRole('button', { name: 'Edit', exact: true }).click()
  await expect(page).toHaveURL(new RegExp(`/login\\?next=.*project.*${PROJECT_ID}.*&ended=1`))
})

test('an admin reaches the admin page and acts as a viewer behind a red bar', async ({ page }) => {
  const backend = await fakeBackend(page, { user: 'ada' })
  await page.goto('/')
  await page.getByRole('link', { name: 'Admin' }).click()
  await expect(page).toHaveURL('/admin')
  const accounts = page.getByRole('table').first()
  await expect(accounts).toContainText('erin')
  await expect(accounts).toContainText('vic')

  await page.getByRole('row', { name: /vic/ }).getByRole('button', { name: 'Act as' }).click()
  const bar = page.locator('.acting-bar')
  await expect(bar).toContainText('ada')
  await expect(bar).toContainText('vic')
  expect(backend.writes).toContain('POST /api/admin/impersonate')

  await bar.getByRole('button', { name: 'Stop acting' }).click()
  await expect(bar).toBeHidden()
  expect(backend.unknown).toEqual([])
})
