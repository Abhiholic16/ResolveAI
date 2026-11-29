import { expect, test, type Page } from '@playwright/test'

const password = process.env.DEMO_SEED_PASSWORD
test.beforeEach(() => {
  if (!password) throw new Error('Set DEMO_SEED_PASSWORD for the seeded local stack.')
})

async function signIn(page: Page, login: string) {
  await page.getByLabel('Login', { exact: true }).fill(login)
  await page.getByLabel('Password', { exact: true }).fill(password!)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

test('employee validates input, signs in with keyboard, refreshes and signs out', async ({ page }) => {
  await page.goto('/tickets')
  await expect(page).toHaveURL(/\/login$/)
  const login = page.getByLabel('Login', { exact: true })
  const passwordInput = page.getByLabel('Password', { exact: true })
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(login).toBeFocused()
  await page.keyboard.type('employee')
  await page.keyboard.press('Tab')
  await expect(passwordInput).toBeFocused()
  await page.keyboard.type('intentionally-incorrect')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('alert')).toHaveText('The login or password is incorrect.')
  await passwordInput.fill(password!)
  await passwordInput.press('Enter')
  await expect(page).toHaveURL(/\/tickets$/)
  await expect(page.getByRole('heading', { name: 'My tickets' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'My tickets' })).toBeVisible()
  await page.getByRole('link', { name: 'System status' }).click()
  await expect(page.getByRole('status')).toHaveText('Operational')
  await page.goBack()
  await expect(page.getByRole('heading', { name: 'My tickets' })).toBeVisible()
  await page.goForward()
  await expect(page.getByRole('status')).toHaveText('Operational')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await page.goBack()
  await expect(page).toHaveURL(/\/login$/)
  expect((await page.request.get('/api/v1/session')).status()).toBe(401)
})

test('employee is denied direct operations access', async ({ page }) => {
  await page.goto('/operations')
  await signIn(page, 'employee')
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible()
  expect((await page.request.get('/api/v1/workspace/operations')).status()).toBe(403)
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible()
})

test('engineer sees only granted queues and is denied approval review', async ({ page }) => {
  await page.goto('/queues')
  await signIn(page, 'engineer')
  await expect(page.getByRole('option', { name: 'Manual Triage' })).toHaveCount(1)
  await expect(page.getByRole('option', { name: 'Identity', exact: true })).toHaveCount(1)
  await expect(page.getByRole('option', { name: 'Connectivity', exact: true })).toHaveCount(0)
  await page.goto('/approvals')
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible()
})

test('approval capability renders its queue on mobile without horizontal overflow', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await page.goto('/approvals')
  await expect(page.getByRole('heading', { name: 'Sign in to ResolveAI' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
  await signIn(page, 'approver')
  await expect(page.getByRole('heading', { name: 'Approval review' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Identity' })).toBeVisible()
  expect((await page.getByRole('banner').boundingBox())?.y).toBeLessThan(180)
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375)
})

test('admin sees live operations and has no automatic approval or ticket access', async ({ page }) => {
  await page.goto('/operations')
  await signIn(page, 'admin')
  await expect(page.getByRole('heading', { name: 'Operations' })).toBeVisible()
  await expect(page.getByRole('status')).toHaveText('Operational')
  await expect(page.getByRole('link', { name: 'Approval review' })).toHaveCount(0)
  await page.goto('/tickets')
  await expect(page.getByRole('heading', { name: 'Access denied' })).toBeVisible()
})

test('anonymous system status stays public and reports real readiness', async ({ page }) => {
  await page.goto('/status')
  await expect(page.getByRole('heading', { name: 'System status' })).toBeVisible()
  await expect(page.getByRole('status')).toHaveText('Operational')
  expect((await page.request.get('/api/v1/health')).ok()).toBe(true)
})
