// Reproducible mobile Lighthouse sampling; one owned Chrome process at a time.
import lighthouse from "lighthouse";
import * as chromeLauncher from "chrome-launcher";
import { chromium } from "playwright";
import fs from "node:fs/promises";
import path from "node:path";
import os from "node:os";
const [origin, output, datasetFile] = process.argv.slice(2);
if (!origin || new URL(origin).hostname !== "127.0.0.1")
  throw new Error("Owned loopback ingress required");
const dataset = JSON.parse(await fs.readFile(datasetFile, "utf8"));
const pages = [
  ["home", "/"],
  ["category", "/categories/politics"],
  ["story", `/stories/${dataset.story_id}`],
  ["search", "/search?q=consortium"],
];
await fs.mkdir(output, { recursive: true });
const samples = [];
for (const [name, route] of pages) {
  for (let repetition = 1; repetition <= 3; repetition++) {
    const chrome = await chromeLauncher.launch({
      chromePath: chromium.executablePath(),
      port: 0,
      chromeFlags: [
        "--headless",
        "--disable-gpu",
        "--no-first-run",
        "--disable-extensions",
        "--disable-background-networking",
      ],
    });
    try {
      const result = await lighthouse(origin + route, {
        port: chrome.port,
        output: ["json", "html"],
        onlyCategories: ["performance", "accessibility"],
        formFactor: "mobile",
        throttlingMethod: "simulate",
        logLevel: "error",
        disableStorageReset: false,
      });
      if (!result) throw new Error("No Lighthouse report");
      await fs.writeFile(
        path.join(output, `${name}-${repetition}.json`),
        result.report[0],
      );
      await fs.writeFile(
        path.join(output, `${name}-${repetition}.html`),
        result.report[1],
      );
      const { lhr } = result;
      const sample = {
        page: name,
        route,
        repetition,
        performance: Math.round(lhr.categories.performance.score * 100),
        accessibility: Math.round(lhr.categories.accessibility.score * 100),
        cls: lhr.audits["cumulative-layout-shift"].numericValue,
        lcp_ms: lhr.audits["largest-contentful-paint"].numericValue,
        runtime_error: lhr.runtimeError ?? null,
        browser_user_agent: lhr.userAgent,
        config: lhr.configSettings,
        benchmark_index: lhr.environment.benchmarkIndex,
        fetch_time: lhr.fetchTime,
      };
      sample.passed =
        sample.performance >= 90 &&
        sample.accessibility >= 95 &&
        sample.cls < 0.1 &&
        !sample.runtime_error;
      samples.push(sample);
      process.stdout.write(JSON.stringify(sample) + "\n");
    } finally {
      await chrome.kill();
    }
    // Respect shared SSR socket-IP quotas and allow each sample to settle.
    await new Promise((done) => setTimeout(done, 5000));
  }
}
await fs.writeFile(
  path.join(output, "summary.json"),
  JSON.stringify(
    {
      lighthouse_version: "13.6.0",
      node_version: process.version,
      hardware: {
        platform: os.platform(),
        release: os.release(),
        cpus: os.cpus().map((cpu) => cpu.model),
        memory_bytes: os.totalmem(),
      },
      dataset,
      cache_policy:
        "new browser profile and cold browser storage per sample; shared server cache, original deadlines retained",
      required: { performance: 90, accessibility: 95, cls_exclusive: 0.1 },
      aggregation: "every sample must pass; no retry/cherry-pick",
      passed: samples.every((sample) => sample.passed),
      samples,
    },
    null,
    2,
  ) + "\n",
);
if (!samples.every((sample) => sample.passed)) process.exitCode = 1;
