// Stage 7.9 only: real-clock visible banner proof against the owned ingress.
import { chromium } from "playwright";
import fs from "node:fs/promises";

const [origin, output, channel = "msedge"] = process.argv.slice(2);
if (!origin || new URL(origin).hostname !== "127.0.0.1" || !output)
  throw new Error("Only the owned loopback acceptance ingress is allowed");
const send = (value) => process.stdout.write(JSON.stringify(value) + "\n");
let browser;
try {
  browser = await chromium.launch({
    headless: true,
    channel: channel === "chromium" ? undefined : channel,
  });
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
  });
  const escaped = [];
  const errors = [];
  const polls = [];
  await context.route("**/*", async (route) => {
    if (new URL(route.request().url()).origin !== origin) {
      escaped.push(new URL(route.request().url()).origin);
      await route.abort();
    } else await route.continue();
  });
  const page = await context.newPage();
  page.on("pageerror", (error) => errors.push(error.name));
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === "/api/v1/updates")
      polls.push(Date.now());
  });
  await page.goto(origin + "/categories/politics", {
    waitUntil: "networkidle",
  });
  await page.getByRole("button", { name: "Cosy", exact: true }).waitFor();
  const refresh = page.getByRole("link", {
    name: "Refresh headlines",
    exact: true,
  });
  await refresh.focus();
  if ((await page.evaluate(() => document.visibilityState)) !== "visible")
    throw new Error("Browser tab is hidden");
  send({
    event: "ready",
    at_ms: Date.now(),
    browser_version: browser.version(),
  });
  const banner = page.getByText("1 new headline across all categories", {
    exact: true,
  });
  // Startup precedes the producer's commit. The parent enforces the actual
  // <=60s commit-to-announcement bound; do not measure it from browser startup.
  await banner.waitFor({ state: "visible", timeout: 120000 });
  const observedAt = Date.now();
  const focused = await refresh.evaluate(
    (element) => document.activeElement === element,
  );
  if (!focused || errors.length || escaped.length)
    throw new Error("Browser focus, script or origin boundary failed");
  const rowsUnchanged =
    (await page.getByRole("link", { name: /Phase7 live-arrival/ }).count()) ===
    0;
  if (!rowsUnchanged)
    throw new Error(
      "Arrival was automatically inserted into the reader snapshot",
    );
  await fs.writeFile(
    output,
    JSON.stringify(
      {
        event: "banner",
        at_ms: observedAt,
        text: await banner.innerText(),
        focus_preserved: focused,
        rows_unchanged: rowsUnchanged,
        polls_at_ms: polls,
        script_errors: errors,
        escaped_origins: escaped,
      },
      null,
      2,
    ) + "\n",
  );
  send({
    event: "banner",
    at_ms: observedAt,
    focus_preserved: focused,
    rows_unchanged: rowsUnchanged,
  });
  await refresh.click();
  await page
    .getByRole("link", { name: /Phase7 live-arrival/ })
    .first()
    .waitFor();
  if (new URL(page.url()).search)
    throw new Error("Feed refresh retained a cursor");
  send({
    event: "refreshed",
    at_ms: Date.now(),
    url_path: new URL(page.url()).pathname,
  });
} catch (error) {
  send({
    event: "failed",
    error: error instanceof Error ? error.message : "Unknown browser failure",
  });
  process.exitCode = 1;
} finally {
  await browser?.close();
}
