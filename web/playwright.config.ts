import { defineConfig, devices } from "@playwright/test";

const phone = { ...devices["Desktop Chrome"], viewport: { width: 360, height: 740 }, hasTouch: true };
const tablet = { ...devices["Desktop Chrome"], viewport: { width: 820, height: 1180 } };

export default defineConfig({
  testDir: "./e2e",
  workers: 2,
  // Files go through the real worker and parser, which take seconds on a busy machine.
  timeout: 60_000,
  expect: { timeout: 20_000 },
  forbidOnly: Boolean(process.env.CI),
  reporter: "list",
  use: { baseURL: process.env.E2E_BASE_URL, trace: "retain-on-failure" },
  projects: [
    { name: "phone", use: phone },
    { name: "tablet", use: tablet },
  ],
});
