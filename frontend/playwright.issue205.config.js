import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  testMatch: [
    'issue-205.spec.js',
    'workspace-referential-desktop.spec.js',
    'workspace-referential-mobile.spec.js',
    'workspace-research-panel.spec.js',
    'home-item-table-183.spec.js',
    'home-transition.spec.js',
  ],
  workers: 1,
  timeout: 60000,
  use: {
    ...devices['Desktop Chrome'],
    baseURL: 'http://127.0.0.1:5185',
    screenshot: 'only-on-failure',
  },
  outputDir: 'test-results/issue205',
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 5185 --strictPort',
    url: 'http://127.0.0.1:5185',
    reuseExistingServer: false,
  },
});
