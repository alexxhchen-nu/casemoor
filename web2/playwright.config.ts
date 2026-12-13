import { defineConfig, devices } from '@playwright/test'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

// Starts the REAL new server (psychtool_next.interfaces.server.main) on a fresh temp
// database with the fake profile and transport, serving the built SPA from web2/dist.
// No API key, no network. `bun run e2e` builds first so dist is current.
// *.e2e.ts keeps specs out of `bun test` discovery.
const PORT = process.env['PSYCHTOOL_E2E_PORT'] ?? '4181'
const python =
  process.env['PSYCHTOOL_PYTHON'] ?? (process.platform === 'win32' ? '.venv\\Scripts\\python.exe' : '.venv/bin/python')
const dbPath = process.env['PSYCHTOOL_E2E_DB_PATH'] ?? join(mkdtempSync(join(tmpdir(), 'psychtool-web2-e2e-')), 'psychtool.db')
process.env['PSYCHTOOL_E2E_DB_PATH'] = dbPath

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
    command: `${python} -m psychtool_next.interfaces.server.main`,
    cwd: '..',
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
    timeout: 120_000,
    env: {
      PSYCHTOOL_PORT: PORT,
      PSYCHTOOL_DB_PATH: dbPath,
      // Pinned so a developer shell cannot point the e2e at a network endpoint.
      PSYCHTOOL_PROFILE: 'fake',
      PSYCHTOOL_TRANSPORT: 'fake',
      PSYCHTOOL_BASE_URL: '',
      PSYCHTOOL_MODEL: '',
      PSYCHTOOL_API_KEY: '',
      PSYCHTOOL_SESSION_TOKEN: '',
    },
  },
})
