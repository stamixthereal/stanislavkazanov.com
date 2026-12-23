// Browser check of the production site, run by .github/workflows/live.yml.
//   npm run test:live                           # https://stanislavkazanov.com
//   LIVE_URL=https://<preview>.pages.dev npm run test:live
import { defineConfig, devices } from "@playwright/test";

const launchOptions = process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {};

export default defineConfig({
  testDir: "tests/live",
  retries: 2,
  reporter: process.env.CI ? [["github"], ["list"]] : "list",
  use: {
    baseURL: process.env.LIVE_URL || "https://stanislavkazanov.com",
    launchOptions,
    trace: "retain-on-failure",
  },
  projects: [{ name: "desktop", use: { ...devices["Desktop Chrome"] } }],
});
