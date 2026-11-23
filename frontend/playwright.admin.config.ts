import { defineConfig } from "@playwright/test";

const origin = "http://127.0.0.1:3189";

export default defineConfig({
  testDir: "./e2e",
  testMatch: "admin.spec.ts",
  workers: 1,
  forbidOnly: true,
  timeout: 30000,
  outputDir:
    process.env.ADMIN_BROWSER_OUTPUT ??
    "../backend/test-results/phase8a-admin-browser",
  reporter: [
    ["line"],
    [
      "json",
      {
        outputFile:
          process.env.ADMIN_BROWSER_REPORT ??
          "../backend/test-results/phase8a-admin-browser/results.json",
      },
    ],
  ],
  use: { baseURL: origin, browserName: "chromium" },
  webServer: {
    command:
      "node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3189",
    url: `${origin}/admin/login`,
    reuseExistingServer: false,
  },
});
