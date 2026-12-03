// Playwright e2e config. Not run in CI.
// Default: expects the API on :8000 (python scripts/dev.py api) and starts the Vite dev server itself.
// Against Docker/Caddy instead: E2E_BASE_URL=http://localhost npm run e2e
import { defineConfig, devices } from "@playwright/test";

const external = process.env.E2E_BASE_URL;

export default defineConfig({
  testDir: "../tests/e2e",
  workers: 1, // both projects share one demo user; running them in parallel races on the same application
  timeout: 60_000,
  use: { baseURL: external ?? "http://localhost:5173", trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile-360", use: { ...devices["Desktop Chrome"], viewport: { width: 360, height: 780 } } },
  ],
  webServer: external
    ? undefined
    : { command: "npm run dev", url: "http://localhost:5173", reuseExistingServer: true, timeout: 60_000 },
});
