import { defineConfig, devices } from '@playwright/test'

const python = process.env.TWIGGY_PYTHON || 'python'
const apiUrl = process.env.TWIGGY_API_URL || 'http://127.0.0.1:8010'
const frontendUrl = process.env.TWIGGY_FRONTEND_URL || 'http://localhost:5173'

export default defineConfig({
  testDir: './tests',
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [
    ['list'],
    ['./report/custom-reporter.ts'],
  ],
  use: {
    baseURL: frontendUrl,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
  ],
  webServer: process.env.TWIGGY_SKIP_WEBSERVER
    ? undefined
    : [
        {
          command: `${python} backend_app.py`,
          cwd: '.',
          url: `${apiUrl}/docs`,
          timeout: 120_000,
          reuseExistingServer: false,
          env: {
            TWIGGY_API_PORT: '8010',
            TWIGGY_MCP_URL: `${apiUrl}/mcp`,
          },
        },
        {
          command: 'npm run dev -- --host 127.0.0.1',
          cwd: '../frontend',
          url: frontendUrl,
          timeout: 120_000,
          reuseExistingServer: false,
          env: { VITE_API_BASE_URL: apiUrl },
        },
      ],
})
