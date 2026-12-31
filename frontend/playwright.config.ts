import { defineConfig, devices } from '@playwright/test';
import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

// The browser tests save sessions too; keep them away from the real history.
const history = join(mkdtempSync(join(tmpdir(), 'codewatch-e2e-')), 'history.db');

export default defineConfig({
  testDir: './e2e',
  timeout: 100_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:5173',
    ...devices['Desktop Chrome'],
    viewport: { width: 1440, height: 1100 },
    channel: 'chrome',
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  webServer: process.env.CODEWATCH_E2E_EXTERNAL ? undefined : [
    {
      command:
        process.platform === 'win32'
          ? '..\\backend\\.venv\\Scripts\\python.exe -m uvicorn backend.main:app --app-dir .. --host 127.0.0.1 --port 8000'
          : '../backend/.venv/bin/python -m uvicorn backend.main:app --app-dir .. --host 127.0.0.1 --port 8000',
      env: { CODEWATCH_HISTORY: history },
      url: 'http://127.0.0.1:8000/health',
      reuseExistingServer: !process.env.CI,
    },
    { command: 'npm run dev', url: 'http://127.0.0.1:5173', reuseExistingServer: !process.env.CI },
  ],
});
