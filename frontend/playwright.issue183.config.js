import { defineConfig, devices } from '@playwright/test';

// All API calls in this suite are intercepted. This server belongs only to this
// worktree; it never connects to the app/backend used for #172 validation.
export default defineConfig({
  testDir: './e2e',
  testMatch: ['home-item-table-183.spec.js', 'home-transition.spec.js'],
  workers: 1,
  timeout: 30000,
  use: {
    ...devices['Desktop Chrome'],
    baseURL: 'http://127.0.0.1:5183',
    screenshot: 'only-on-failure',
  },
  outputDir: 'test-results/issue183',
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 5183 --strictPort',
    url: 'http://127.0.0.1:5183',
    reuseExistingServer: false,
  },
});
