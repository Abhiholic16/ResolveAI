import { expect, test } from '@playwright/test'

test('employee can read a current cited procedure and confirm its outcome', async ({ page }) => {
  test.skip(process.env.DEMO_PHASE3_BROWSER !== 'true', 'Requires the isolated Phase 3 stack with live Gemini.')
  test.setTimeout(65_000)
  await page.goto('/tickets/new')
  await page.getByLabel('Login', { exact: true }).fill('employee')
  await page.getByLabel('Password', { exact: true }).fill(process.env.DEMO_SEED_PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).press('Enter')
  await page.getByLabel('Summary').fill('New development connectivity issue')
  await page.getByLabel('Description').fill('On terminal wifi, Quartz Tunnel returns QT-714 and the connection stalls.')
  await page.getByLabel('Reported impact').selectOption('individual')
  await page.getByRole('button', { name: 'Submit ticket' }).press('Enter')
  await expect(page.getByRole('heading', { name: 'Suggested steps' })).toBeVisible({ timeout: 45_000 })
  const source = page.getByRole('link', { name: /Quartz Tunnel QT-714.*version 1/ })
  const href = await source.getAttribute('href')
  const citation = await page.request.get(href!)
  expect(citation.ok()).toBeTruthy()
  expect((await citation.json()).version).toBe(1)
  await page.getByRole('button', { name: 'Yes, resolved' }).press('Enter')
  await expect(page.getByText('Resolved', { exact: true })).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('The employee confirmed the cited steps resolved the issue.')).toBeVisible()

  await page.goto('/tickets/new')
  await page.getByLabel('Summary').fill('Similar connectivity issue on a different network')
  await page.getByLabel('Description').fill('Quartz Tunnel returns QT-714 and the connection stalls on company ethernet.')
  await page.getByLabel('Reported impact').selectOption('individual')
  await page.getByRole('button', { name: 'Submit ticket' }).press('Enter')
  await expect(page.getByRole('button', { name: 'Send clarification' })).toBeVisible({ timeout: 25_000 })
  await expect(page.getByRole('heading', { name: 'Suggested steps' })).toHaveCount(0)
})

test('the engineer handoff includes historical evidence the employee cannot read', async ({ page, browser }) => {
  test.skip(process.env.DEMO_PHASE3_BROWSER !== 'true', 'Requires the isolated Phase 3 stack.')
  test.setTimeout(65_000)
  await page.goto('/tickets/new')
  await page.getByLabel('Login', { exact: true }).fill('employee')
  await page.getByLabel('Password', { exact: true }).fill(process.env.DEMO_SEED_PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).press('Enter')
  await page.getByLabel('Summary').fill('Unidentified workspace issue')
  await page.getByLabel('Description').fill('An unidentified tool inside Alder Workspace shows AW-991. No app name is visible.')
  await page.getByLabel('Reported impact').selectOption('team')
  await page.getByRole('button', { name: 'Submit ticket' }).press('Enter')
  await expect(page.getByText('Support is reviewing the ticket.')).toBeVisible({ timeout: 25_000 })
  await expect(page.getByText('Potential historical matches')).toHaveCount(0)
  const pathname = new URL(page.url()).pathname

  const staff = await browser.newPage()
  await staff.goto('/queues' + pathname.slice(8))
  await staff.getByLabel('Login', { exact: true }).fill('engineer')
  await staff.getByLabel('Password', { exact: true }).fill(process.env.DEMO_SEED_PASSWORD!)
  await staff.getByRole('button', { name: 'Sign in' }).press('Enter')
  await expect(staff.getByRole('heading', { name: 'Investigation handoff' })).toBeVisible()
  await expect(staff.getByText('Impact unverified')).toBeVisible()
  const source = staff.getByRole('link', { name: 'Alder Workspace AW-991 resolved case' })
  await expect(source).toBeVisible()
  const href = await source.getAttribute('href')
  expect((await staff.request.get(href!)).ok()).toBeTruthy()
  expect((await page.request.get(href!)).status()).toBe(404)
  await staff.close()
})


test('a scoped engineer can continue an open investigation with a verified suggestion', async ({ page, browser }) => {
  test.skip(process.env.DEMO_PHASE3_BROWSER !== 'true', 'Requires the isolated Phase 3 stack with live Gemini.')
  test.setTimeout(70_000)
  await page.goto('/tickets/new')
  await page.getByLabel('Login', { exact: true }).fill('employee')
  await page.getByLabel('Password', { exact: true }).fill(process.env.DEMO_SEED_PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).press('Enter')
  await page.getByLabel('Summary').fill('VPN needs clarification')
  await page.getByLabel('Description').fill('My VPN does not connect.')
  await page.getByLabel('Reported impact').selectOption('individual')
  await page.getByRole('button', { name: 'Submit ticket' }).press('Enter')
  await expect(page.getByRole('button', { name: 'Send clarification' })).toBeVisible({ timeout: 25_000 })
  const pathname = new URL(page.url()).pathname
  const staff = await browser.newPage()
  await staff.goto('/queues' + pathname.slice(8))
  await staff.getByLabel('Login', { exact: true }).fill('engineer')
  await staff.getByLabel('Password', { exact: true }).fill(process.env.DEMO_SEED_PASSWORD!)
  await staff.getByRole('button', { name: 'Sign in' }).press('Enter')
  const suggestion = 'Linden VPN shows LV-104 before I can sign in on a new network.'
  await staff.getByLabel('Verified investigation suggestion').fill(suggestion)
  await staff.getByRole('button', { name: 'Continue investigation' }).press('Enter')
  await expect(staff.getByText('Suggestion submitted for investigation.')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Suggested steps' })).toBeVisible({ timeout: 35_000 })
  await expect(page.getByText(suggestion, { exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: 'No, issue continues' }).press('Enter')
  await expect(staff.getByText('Confirmation negative')).toBeVisible({ timeout: 15_000 })
  const citation = staff.getByRole('link', { name: /Linden VPN LV-104.*version 2/ })
  await expect(citation).toBeVisible()
  expect((await staff.request.get((await citation.getAttribute('href'))!)).ok()).toBeTruthy()
  await staff.close()
})


test('reviewed paraphrases retrieve guidance in Identity, Collaboration and Applications', async ({ page }) => {
  test.skip(process.env.DEMO_PHASE3_BROWSER !== 'true', 'Requires the isolated Phase 3 stack with live Gemini.')
  test.setTimeout(125_000)
  await page.goto('/tickets/new')
  await page.getByLabel('Login', { exact: true }).fill('employee')
  await page.getByLabel('Password', { exact: true }).fill(process.env.DEMO_SEED_PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).press('Enter')
  await expect(page.getByLabel('Summary')).toBeVisible()
  const reports = [
    ['Willow Sign-In WS-228', 'Willow Sign-In shows WS-228 after my approval prompt expired.'],
    ['Juniper Mail JM-312', 'Juniper Mail shows JM-312 and messages stopped arriving in the desktop window.'],
    ['Cedar Sketch CS-417', 'When I open a project in read-only preview, Cedar Sketch shows CS-417.'],
  ] as const
  for (const [title, report] of reports) {
    await page.goto('/tickets/new')
    await page.getByLabel('Summary').fill(title + ' recurrence')
    await page.getByLabel('Description').fill(report)
    await page.getByLabel('Reported impact').selectOption('individual')
    await page.getByRole('button', { name: 'Submit ticket' }).press('Enter')
    await expect(page.getByRole('link', { name: new RegExp('^' + title + '.*version 2$') })).toBeVisible({ timeout: 32_000 })
    await expect(page.getByRole('button', { name: 'Yes, resolved' })).toBeVisible()
  }
})
