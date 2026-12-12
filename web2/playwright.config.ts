import { defineConfig, devices } from '@playwright/test'

// Serves the built SPA with `vite preview`; no backend, network or API key.
// *.e2e.ts keeps specs out of `bun test` discovery.
export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.e2e.ts',
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  projects: [
    {
      name: 'chromium',
      // PW_CHROMIUM_CHANNEL=chrome runs against a system Chrome.
      use: {
        ...devices['Desktop Chrome'],
        ...(process.env['PW_CHROMIUM_CHANNEL']
          ? { channel: process.env['PW_CHROMIUM_CHANNEL'] }
          : {}),
      },
    },
  ],
  use: { baseURL: 'http://127.0.0.1:4174' },
  webServer: {
    command: 'bun run preview --host 127.0.0.1 --port 4174 --strictPort',
    url: 'http://127.0.0.1:4174',
    reuseExistingServer: false,
    timeout: 60_000,
  },
})
