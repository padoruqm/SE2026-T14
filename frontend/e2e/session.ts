import type { Page } from '@playwright/test'

/** Answers GET /api/auth/me so the app treats the page as signed in. */
export async function mockSession(page: Page, role: 'editor' | 'viewer' = 'editor') {
  await page.route('**/api/auth/me', (route) =>
    route.fulfill({
      status: 200,
      json: { user: { id: 'usr_e2e', username: 'e2e', role } },
    }),
  )
}
