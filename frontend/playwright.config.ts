import { defineConfig } from "@playwright/test";
import path from "node:path";

const origin = process.env.E2E_BASE_URL;
if (!origin || new URL(origin).hostname !== "127.0.0.1")
  throw new Error(
    "Run the isolated acceptance runner; E2E requires its loopback ingress",
  );
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  forbidOnly: true,
  retries: 0,
  timeout: 45000,
  expect: { timeout: 10000 },
  outputDir:
    process.env.E2E_ARTIFACTS ?? "../backend/test-results/phase710-browser",
  reporter: [
    ["line"],
    [
      "json",
      {
        outputFile:
          process.env.E2E_REPORT ??
          "../backend/test-results/phase710-browser/results.json",
      },
    ],
  ],
  use: {
    baseURL: origin,
    browserName: "chromium",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "public", testMatch: "public.spec.ts" },
    { name: "outage", testMatch: "outage.spec.ts" },
  ],
  snapshotPathTemplate: path.join("{testDir}", "snapshots", "{arg}{ext}"),
});
