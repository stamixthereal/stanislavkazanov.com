// Browser tests against a local server that sends the production headers (scripts/serve.mjs).
// They test the built site in dist/: run `npm run build` first (`npm test` does it).
// Tests of the live site are in tests/live/ and use playwright.live.config.js.
//
// CI runs every project. Locally you need only Chrome, for example:
//   CHROME_PATH=/path/to/chrome npm test -- --project=desktop --project=phone --project=layout
import { defineConfig, devices } from "@playwright/test";

const port = 4173;
const chromium = process.env.CHROME_PATH ? { launchOptions: { executablePath: process.env.CHROME_PATH } } : {};
const behaviour = /site\.spec\.js/;
const layout = /layout\.spec\.js/;

export default defineConfig({
  testDir: "tests",
  testIgnore: "live/**",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop", testMatch: behaviour, use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 }, ...chromium } },
    { name: "phone", testMatch: behaviour, use: { ...devices["Pixel 7"], viewport: { width: 360, height: 740 }, ...chromium } },
    // Sets its own screen sizes, so it runs once.
    { name: "layout", testMatch: layout, use: { ...devices["Desktop Chrome"], ...chromium } },
    { name: "iphone", testMatch: behaviour, use: { ...devices["iPhone 15"] } },
    { name: "safari", testMatch: behaviour, use: { ...devices["Desktop Safari"] } },
    { name: "firefox", testMatch: behaviour, use: { ...devices["Desktop Firefox"] } },
    { name: "layout in safari", testMatch: layout, grep: /small phone|iPhone|tablet|desktop/, use: { ...devices["Desktop Safari"] } },
  ],
  webServer: {
    command: `node scripts/serve.mjs dist ${port}`,
    url: `http://127.0.0.1:${port}/`,
    reuseExistingServer: !process.env.CI,
    stdout: "ignore",
  },
});
