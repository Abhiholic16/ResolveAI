import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e',
  workers: 1,
  use: {
    baseURL: process.env.DEMO_BASE_URL ?? 'http://127.0.0.1:8080',
    channel: process.env.DEMO_BROWSER_CHANNEL || undefined,
    trace: 'off',
    screenshot: 'off',
    video: 'off',
  },
})
