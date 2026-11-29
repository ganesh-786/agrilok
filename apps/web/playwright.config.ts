import { defineConfig, devices } from "@playwright/test";

// The runner (scripts/test-e2e.mjs) starts the app on E2E_PORT.
const port = process.env.E2E_PORT ?? "3000";

export default defineConfig({
  testDir: "./tests/e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: process.env.CI ? 1 : undefined,
  reporter: process.env.CI ? "github" : "list",
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["Pixel 5"] } },
    // A current installed browser as a phone, when asked for. The bundled
    // Chromium once laid out a percentage height differently and hid a clipped
    // button from these tests (tests/e2e/lead-action.spec.ts).
    ...(process.env.E2E_BROWSER_PATH
      ? [
          {
            name: "installed-phone",
            use: {
              ...devices["Pixel 5"],
              launchOptions: { executablePath: process.env.E2E_BROWSER_PATH },
            },
          },
        ]
      : []),
  ],
});
