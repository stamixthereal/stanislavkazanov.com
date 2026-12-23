// Browser tests against a local server that sends the production headers (scripts/serve.mjs).
// Tests of the live site are in tests/live/ and use playwright.live.config.js.
// CI installs Chromium with `npx playwright install --with-deps chromium`.
// Locally you can point to an installed Chrome instead: CHROME_PATH=/path/to/chrome npm test
import { defineConfig, devices } from "@playwright/test";

const port = 4173;
const launchOptions = process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {};

export default defineConfig({
  testDir: "tests",
  testIgnore: "live/**",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    launchOptions,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "phone", use: { ...devices["Pixel 7"], viewport: { width: 360, height: 740 } } },
  ],
  webServer: {
    command: `node scripts/serve.mjs public ${port}`,
    url: `http://127.0.0.1:${port}/`,
    reuseExistingServer: !process.env.CI,
    stdout: "ignore",
  },
});
