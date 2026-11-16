import AxeBuilder from "@axe-core/playwright";
import { test, expect, dataset, routes } from "./fixtures";

for (const [name, url] of routes) {
  test(`P7-02 P7-03 P7-04 P7-12 ${name} server content and safe attribution`, async ({
    page,
  }) => {
    const response = await page.goto(url);
    expect(response?.status()).toBe(200);
    expect(response?.headers()["cache-control"]).toContain("no-store");
    await expect(page.locator("main h1")).toBeVisible();
    await expect(page.locator("img,svg,canvas")).toHaveCount(0);
    const links = page.locator('main a[target="_blank"]');
    for (const link of await links.all()) {
      expect(await link.getAttribute("rel")).toContain("noopener");
      expect(await link.getAttribute("rel")).toContain("noreferrer");
    }
    if (name === "handoff")
      await page
        .getByRole("button", { name: "Stop automatic navigation" })
        .click();
    if (name === "story") {
      await expect(
        page.getByText("45 outlets reporting", { exact: true }),
      ).toBeVisible();
      await expect(page.locator(".coverage-section .headline-row")).toHaveCount(
        20,
      );
    }
  });

  test(`P7-12 P7-19 ${name} axe scan`, async ({ page }, info) => {
    await page.goto(url);
    if (name === "handoff")
      await page
        .getByRole("button", { name: "Stop automatic navigation" })
        .click();
    const result = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
    await info.attach("axe", {
      body: JSON.stringify(result),
      contentType: "application/json",
    });
    expect(result.violations).toEqual([]);
  });
}

test.describe("No JavaScript core journeys", () => {
  test.use({ javaScriptEnabled: false });
  for (const [name, url] of routes) {
    test(`P7-12 P7-17 ${name} remains usable without scripts`, async ({
      page,
    }) => {
      const response = await page.goto(url);
      expect(response?.status()).toBe(200);
      await expect(page.locator("main h1")).toBeVisible();
      if (name === "home") {
        await expect(page.getByText("Reading density: Cosy")).toBeVisible();
        await expect(
          page.getByRole("button", { name: "Load more" }),
        ).toHaveCount(0);
      }
      if (name === "handoff") {
        await page.getByRole("link", { name: "Continue now" }).click();
        await expect(
          page.getByRole("heading", { name: "Owned fixture publisher" }),
        ).toBeVisible();
      }
      if (name === "story") {
        await page
          .getByRole("navigation", { name: "Story coverage pages" })
          .getByRole("link", { name: "Next page" })
          .click();
        await expect(
          page.locator(".coverage-section .headline-row"),
        ).toHaveCount(20);
        expect(page.url()).toContain("cursor=");
      }
    });
  }
  for (const url of [
    "/categories/absent",
    "/tags/absent",
    "/publishers/absent",
    "/stories/9999999",
    "/out/9999999",
    "/unknown-route",
  ]) {
    test(`P7-12 visible true 404 ${url}`, async ({ page }) => {
      const response = await page.goto(url);
      expect(response?.status()).toBe(404);
      await expect(
        page.getByRole("heading", { name: "Page not found" }),
      ).toBeVisible();
      await expect(
        page.getByRole("link", { name: "Return to the latest headlines" }),
      ).toBeVisible();
    });
  }
  test("P7-05 native Unicode and phrase/exclusion search", async ({ page }) => {
    await page.goto("/search");
    await page
      .getByLabel("Search headlines", { exact: true })
      .fill('"Abuja rail" -unrelated');
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(page.locator(".headline-row").first()).toBeVisible();
    await page.getByLabel("Search headlines", { exact: true }).fill("Oyo");
    await page.getByRole("button", { name: "Search", exact: true }).click();
    await expect(page.locator(".headline-title").first()).toContainText("Ọ̀yọ́");
  });
});

test("P7-06 load more preserves rows/order/focus and coverage count", async ({
  page,
}) => {
  await page.goto(`/stories/${dataset.story_id}`);
  const rows = page.locator(".coverage-section .headline-row");
  const first = await rows.first().innerText();
  const load = page.getByRole("button", { name: "Load more", exact: true });
  await load.focus();
  await load.click();
  await expect(rows).toHaveCount(40);
  await expect(load).toBeFocused();
  expect(await rows.first().innerText()).toBe(first);
  await load.click();
  await expect(rows).toHaveCount(45);
  await expect(
    page.getByText("45 outlets reporting", { exact: true }),
  ).toBeVisible();
});

test("P7-06 retry and expired cursor recovery retain displayed rows", async ({
  page,
}) => {
  await page.goto(`/publishers/${dataset.publisher_slug}`);
  const rows = page.locator(".article-section .headline-row");
  const load = page.getByRole("button", { name: "Load more", exact: true });
  await page.route("**/api/v1/articles?*", (route) =>
    route.fulfill({
      status: 503,
      headers: {
        "content-type": "application/problem+json",
        "retry-after": "1",
      },
      body: JSON.stringify({
        status: 503,
        code: "service_unavailable",
        title: "Owned fixture failure",
      }),
    }),
  );
  await load.click();
  await expect(page.getByText(/Please wait/)).toBeVisible();
  await expect(rows).toHaveCount(20);
  await page.unroute("**/api/v1/articles?*");
  await expect(load).toHaveAttribute("aria-disabled", "false");
  await load.click();
  await expect(rows).toHaveCount(40);
  await page.route("**/api/v1/articles?*", (route) =>
    route.fulfill({
      status: 400,
      headers: { "content-type": "application/problem+json" },
      body: JSON.stringify({
        status: 400,
        code: "invalid_cursor",
        title: "Owned expired cursor",
      }),
    }),
  );
  await load.click();
  await expect(rows).toHaveCount(40);
  await expect(
    page.getByRole("link", { name: "Restart from the first page" }),
  ).toHaveAttribute("href", `/publishers/${dataset.publisher_slug}`);
});

test("P7-05 escaped search and keyboard publisher selection", async ({
  page,
}) => {
  await page.goto(
    "/search?q=" + encodeURIComponent("<script>alert(1)</script>"),
  );
  await expect(page.locator("main")).toContainText("<script>alert(1)</script>");
  const combo = page.getByRole("combobox", { name: "Find publisher by name" });
  await combo.fill("Coverage");
  await expect(
    page.getByRole("listbox").getByRole("option").first(),
  ).toBeVisible();
  await combo.press("ArrowDown");
  await combo.press("Enter");
  await expect(
    page.getByLabel("Publisher (optional)", { exact: true }),
  ).toHaveValue(/^coverage-/);
});

test("P7-12 P7-20 skip link and keyboard density preserve feed", async ({
  page,
}) => {
  await page.goto("/");
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "Skip to news content" }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("main")).toBeFocused();
  const first = await page
    .locator(".article-section .headline-title")
    .first()
    .innerText();
  const padding: number[] = [];
  for (const name of ["Compact", "Cosy", "Comfortable"]) {
    const button = page.getByRole("button", { name, exact: true });
    await button.focus();
    await button.press("Space");
    await expect(button).toHaveAttribute("aria-pressed", "true");
    await expect(button).toBeFocused();
    padding.push(
      await page
        .locator(".article-section .headline-row")
        .first()
        .evaluate((row) => parseFloat(getComputedStyle(row).paddingTop)),
    );
  }
  expect(padding[0]).toBeLessThan(padding[1]);
  expect(padding[1]).toBeLessThan(padding[2]);
  expect(
    await page.locator(".article-section .headline-title").first().innerText(),
  ).toBe(first);
});

for (const width of [360, 768, 1440]) {
  test(`P7-16 P7-19 P7-21 responsive Unicode feed ${width}px and 200% zoom`, async ({
    page,
  }, info) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await expect(
      page.locator(".headline-title").filter({ hasText: "Ọ̀yọ́" }).first(),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 2,
      ),
    ).toBe(true);
    await info.attach(`home-${width}`, {
      body: await page.screenshot({ fullPage: true }),
      contentType: "image/png",
    });
    await page.evaluate(() => {
      document.documentElement.style.zoom = "2";
    });
    expect(
      await page.evaluate(
        () =>
          document.documentElement.getBoundingClientRect().width <=
          innerWidth + 2,
      ),
    ).toBe(true);
    await info.attach(`home-${width}-zoom200`, {
      body: await page.screenshot({ fullPage: true }),
      contentType: "image/png",
    });
  });
}

test("P7-17 P7-18 branded automatic and stopped/manual publisher journey", async ({
  page,
}) => {
  await page.goto(`/out/${dataset.article_id}`);
  await expect(
    page.getByRole("heading", { name: "Owned fixture publisher" }),
  ).toBeVisible();
  await page.goto(`/out/${dataset.article_id}`);
  await page.getByRole("button", { name: "Stop automatic navigation" }).click();
  await expect(
    page.getByText(
      "Automatic navigation stopped. Continue when you are ready.",
    ),
  ).toBeVisible();
  expect(new URL(page.url()).pathname).toBe(`/out/${dataset.article_id}`);
  await expect(page.locator('[data-ad-slot="active"]')).toHaveCount(0);
  await page.getByRole("link", { name: "Continue now" }).click();
  await expect(
    page.getByRole("heading", { name: "Owned fixture publisher" }),
  ).toBeVisible();
});

test("P7-03 empty and unsupported/expired navigation states stay distinct", async ({
  page,
}) => {
  await page.goto(`/categories/${dataset.empty_category_slug}`);
  await expect(page.locator("main")).toContainText(
    /No headlines|No reports|No news/i,
  );
  await page.goto("/?stories_cursor=invalid");
  await expect(
    page.getByText("This page link is invalid or has expired."),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Latest headlines", exact: true }),
  ).toBeVisible();
});

test("P7-13 unchanged real socket-IP quota rejects forwarded-IP bypass", async ({
  request,
}, info) => {
  const counts: Record<number, number> = {};
  let retry = 0;
  for (let index = 0; index < 121; index++) {
    const response = await request.get("/api/v1/articles?limit=1");
    counts[response.status()] = (counts[response.status()] ?? 0) + 1;
    if (response.status() === 429) {
      retry = Number(response.headers()["retry-after"]);
      break;
    }
    expect(response.status()).toBe(200);
  }
  expect(counts[429]).toBeGreaterThan(0);
  expect(retry).toBeGreaterThan(0);
  const forwarded = await request.get("/api/v1/articles?limit=1", {
    headers: {
      "X-Forwarded-For": "203.0.113.99",
      Forwarded: "for=203.0.113.99",
    },
  });
  expect(forwarded.status()).toBe(429);
  await info.attach("quota", {
    body: JSON.stringify({
      counts,
      retry_after_seconds: retry,
      forwarded_status: forwarded.status(),
    }),
    contentType: "application/json",
  });
});
