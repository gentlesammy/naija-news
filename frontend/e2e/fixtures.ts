import { test as base, expect } from "@playwright/test";
import fs from "node:fs";
export type Dataset = {
  story_id: number;
  article_id: number;
  unicode_article_id: number;
  publisher_slug: string;
  tag_slug: string;
  empty_category_slug: string;
  coverage_members: number;
  state: { articles: number };
};
if (!process.env.E2E_DATA_FILE)
  throw new Error("Owned fixture dataset is required");
export const dataset = JSON.parse(
  fs.readFileSync(process.env.E2E_DATA_FILE, "utf8"),
) as Dataset;
export const routes = [
  ["home", "/"],
  ["category", "/categories/politics"],
  ["tag", `/tags/${dataset.tag_slug}`],
  ["publisher", `/publishers/${dataset.publisher_slug}`],
  ["story", `/stories/${dataset.story_id}`],
  ["search", "/search?q=consortium"],
  ["handoff", `/out/${dataset.article_id}`],
] as const;

export const test = base.extend<{ boundary: void }>({
  boundary: [
    async ({ context }, use) => {
      const escaped: string[] = [];
      const errors: string[] = [];
      const origin = process.env.E2E_BASE_URL!;
      context.on("page", (page) =>
        page.on("pageerror", (error) => errors.push(error.name)),
      );
      await context.route("**/*", async (route) => {
        const url = new URL(route.request().url());
        if (url.origin === origin) await route.continue();
        else if (url.hostname === "phase7.publisher.example")
          await route.fulfill({
            status: 200,
            contentType: "text/html",
            body: '<!doctype html><html lang="en"><title>Owned publisher</title><body><main><h1>Owned fixture publisher</h1></main></body></html>',
          });
        else {
          escaped.push(url.origin);
          await route.abort();
        }
      });
      await use();
      expect(
        escaped,
        "Page requests must stay in the owned fixture boundary",
      ).toEqual([]);
      expect(errors, "Page scripts must not fail").toEqual([]);
    },
    { auto: true },
  ],
});

// SSR misses share the real frontend socket-IP quota. Pace independent cases;
// do not change the API limiter or disguise requests as other clients.
test.afterEach(async () => {
  await new Promise((done) => setTimeout(done, 3000));
});
export { expect };
