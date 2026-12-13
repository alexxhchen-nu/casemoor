import { defineConfig, devices } from '@playwright/test'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

// Starts the REAL new server (casemoor.interfaces.server.main) on a fresh temp
// database with the fake profile and transport, serving the built SPA from web2/dist.
// No API key, no network. `bun run e2e` builds first so dist is current.
// *.e2e.ts keeps specs out of `bun test` discovery.
const PORT = process.env['CASEMOOR_E2E_PORT'] ?? '4181'
const python =
  process.env['CASEMOOR_PYTHON'] ?? (process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python')
const dbPath = process.env['CASEMOOR_E2E_DB_PATH'] ?? join(mkdtempSync(join(tmpdir(), 'casemoor-web2-e2e-')), 'casemoor.db')
process.env['CASEMOOR_E2E_DB_PATH'] = dbPath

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
  use: { baseURL: `http://127.0.0.1:${PORT}` },
  webServer: {
    command: `${python} -m casemoor.interfaces.server.main`,
    cwd: '..',
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      CASEMOOR_PORT: PORT,
      CASEMOOR_DB_PATH: dbPath,
      // Pinned so a developer shell cannot point the e2e at a network endpoint.
      CASEMOOR_PROFILE: 'fake',
      CASEMOOR_TRANSPORT: 'fake',
      CASEMOOR_BASE_URL: '',
      CASEMOOR_MODEL: '',
      CASEMOOR_API_KEY: '',
      CASEMOOR_SESSION_TOKEN: '',
    },
  },
})
