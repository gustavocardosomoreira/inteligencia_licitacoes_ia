import { defineConfig, devices } from '@playwright/test';

const remoteBaseURL = process.env.E2E_BASE_URL?.trim();
const baseURL = remoteBaseURL || 'http://127.0.0.1:5173';

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  timeout: 5 * 60 * 1000,
  expect: { timeout: 30 * 1000 },
  reporter: process.env.CI ? [['html', { open: 'never' }], ['list']] : 'list',
  use: {
    baseURL,
    actionTimeout: 30 * 1000,
    navigationTimeout: 60 * 1000,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    video: 'retain-on-failure',
  },
  projects: [
    {
      name: 'railway-chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  outputDir: 'test-results/e2e-artifacts',
  webServer: remoteBaseURL
    ? undefined
    : [
        {
          command: 'python e2e_server.py',
          cwd: '../backend',
          url: 'http://127.0.0.1:8000/health',
          reuseExistingServer: false,
          timeout: 120_000,
        },
        {
          command: 'npm run dev -- --host 127.0.0.1 --port 5173',
          cwd: '.',
          url: 'http://127.0.0.1:5173',
          reuseExistingServer: false,
          timeout: 120_000,
        },
      ],
});
