import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

/**
 * WP-0.5 Playwright scaffold.
 *
 * - webServer reuses `bash scripts/run.sh`, which starts Django on
 *   127.0.0.1:8000 (and runworker once WP-3.8 lands).
 * - Exactly two viewport projects; the specs branch on `project.name`.
 * - One worker: the Django dev server + SQLite are shared state.
 */
export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 30_000,
  expect: { timeout: 5_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://127.0.0.1:8000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "off",
  },
  projects: [
    {
      name: "desktop",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1280, height: 800 },
      },
    },
    {
      name: "mobile",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 375, height: 812 },
        isMobile: true,
        hasTouch: true,
      },
    },
  ],
  webServer: {
    command: "bash scripts/run.sh",
    cwd: path.resolve(__dirname, ".."),
    url: "http://127.0.0.1:8000/login/",
    timeout: 120_000,
    reuseExistingServer: !process.env.CI,
    stdout: "pipe",
    stderr: "pipe",
  },
});