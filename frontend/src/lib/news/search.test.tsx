import { render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
vi.mock("server-only", () => ({}));
vi.mock("next/server", () => ({ connection: async () => undefined }));
import Search, { metadata } from "@/app/(public)/search/page";
import {
  article,
  category,
  fixtureApi,
  jsonResponse,
  problem,
  pageMeta,
} from "./fixtures.test-support";
import type { SearchParams } from "./route-state";
const page = (params: SearchParams = {}) =>
  Search({ searchParams: Promise.resolve(params) });
beforeEach(() => {
  vi.stubEnv("API_INTERNAL_URL", "http://fixture.test");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});
function transport(override?: (url: URL) => Response | undefined) {
  const fetch = fixtureApi(
    (url) =>
      override?.(url) ??
      (url.pathname === "/api/v1/search"
        ? jsonResponse({ data: [article], meta: pageMeta })
        : undefined),
  );
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
describe("server search route", () => {
  it("renders a labelled native GET form and no search call on the initial page", async () => {
    const fetch = transport();
    const html = renderToStaticMarkup(await page());
    expect(html).toContain('action="/search"');
    expect(html).toContain('method="get"');
    expect(html).toContain('name="q"');
    expect(html).toContain('name="category"');
    expect(html).toContain('name="publisher"');
    expect(html).not.toContain('role="combobox"');
    expect(html).not.toContain('name="cursor"');
    expect(
      fetch.mock.calls.map(([url]) => new URL(String(url)).pathname),
    ).toEqual(["/api/v1/categories"]);
    expect(metadata).toMatchObject({
      robots: { index: false, follow: false },
      referrer: "no-referrer",
    });
  });
  it.each([
    "Oyo",
    "\u1ecc\u0300y\u1ecd\u0301",
    '"fuel subsidy" -petrol',
    "Tinubu OR subsidy",
  ])("preserves exact API query %j and both filters", async (q) => {
    const fetch = transport();
    render(await page({ q, category: "politics", publisher: "punch" }));
    expect(
      screen.getByRole("link", { name: /New report from Oyo/ }),
    ).toHaveAttribute("href", "/out/4");
    const call = fetch.mock.calls.find(
      ([url]) => new URL(String(url)).pathname === "/api/v1/search",
    )!;
    expect(Object.fromEntries(new URL(String(call[0])).searchParams)).toEqual({
      q,
      category: "politics",
      publisher: "punch",
      limit: "20",
    });
    expect(call[1]).toMatchObject({
      cache: "no-store",
      credentials: "omit",
      redirect: "error",
    });
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it("renders search terms as escaped text and category names as real options", async () => {
    transport();
    const html = renderToStaticMarkup(
      await page({ q: '<script>alert("x")</script>' }),
    );
    expect(html).toContain("&lt;script&gt;");
    expect(html).not.toContain("<script>");
    expect(html).toContain(category.name);
  });
  it("retains missing-from-first-page category selections without inventing a display name", async () => {
    transport();
    render(await page({ q: "news", category: "later-page-category" }));
    expect(screen.getByLabelText("Category (optional)")).toHaveValue(
      "later-page-category",
    );
  });
  it("shows an explicit empty result state", async () => {
    transport((url) =>
      url.pathname === "/api/v1/search"
        ? jsonResponse({ data: [], meta: pageMeta })
        : undefined,
    );
    render(await page({ q: "no match" }));
    expect(screen.getByText("No matching headlines")).toBeInTheDocument();
  });
  it("rejects structural/text requests before making a dedicated search call", async () => {
    const fetch = transport();
    render(await page({ q: ["one", "two"] }));
    expect(screen.getByText("Check this search request")).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it.each([
    [400, "invalid_search_query", "Check your search terms"],
    [404, "not_found", "A search filter is unavailable"],
    [422, "validation_failed", "Check your search filters"],
    [429, "rate_limited", "Search is temporarily unavailable"],
    [503, "service_unavailable", "Search is temporarily unavailable"],
  ] as const)(
    "handles API %s/%s without automatic retries",
    async (status, code, title) => {
      const fetch = transport((url) =>
        url.pathname === "/api/v1/search" ? problem(status, code) : undefined,
      );
      const html = renderToStaticMarkup(await page({ q: "news" }));
      expect(html).toContain(title);
      expect(fetch).toHaveBeenCalledTimes(2);
      if ([429, 503].includes(status))
        expect(html).toContain("try again in 5 seconds");
    },
  );
  it("preserves filters on next/restart links", async () => {
    transport((url) =>
      url.pathname === "/api/v1/search"
        ? jsonResponse({
            data: [article],
            meta: { has_more: true, next_cursor: "opaque+/=" },
          })
        : undefined,
    );
    render(
      await page({
        q: '"fuel subsidy"',
        category: "politics",
        publisher: "punch",
      }),
    );
    const href = screen
      .getByRole("link", { name: "Next page" })
      .getAttribute("href")!;
    expect(
      Object.fromEntries(new URL(href, "https://news.test").searchParams),
    ).toEqual({
      q: '"fuel subsidy"',
      category: "politics",
      publisher: "punch",
      cursor: "opaque+/=",
    });
  });
  it("offers cursor-free recovery with query and filters, without old result rows", async () => {
    transport((url) =>
      url.pathname === "/api/v1/search"
        ? problem(400, "invalid_cursor")
        : undefined,
    );
    render(
      await page({
        q: "news",
        category: "politics",
        publisher: "punch",
        cursor: "expired",
      }),
    );
    const href = screen
      .getByRole("link", { name: "Restart this search" })
      .getAttribute("href")!;
    expect(
      Object.fromEntries(new URL(href, "https://news.test").searchParams),
    ).toEqual({ q: "news", category: "politics", publisher: "punch" });
    expect(screen.queryByText(article.title)).toBeNull();
  });
});
