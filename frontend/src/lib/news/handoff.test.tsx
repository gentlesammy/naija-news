import { render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
vi.mock("server-only", () => ({}));
vi.mock("next/server", () => ({ connection: async () => undefined }));
vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
}));
import OutPage, { metadata } from "@/app/(public)/out/[id]/page";
import { HandoffPage } from "./handoff";
import { articleHref } from "@/lib/article-link";
import { HeadlineList, StoryList } from "@/components/headline-list";
import { StoryPage } from "./pages";
import {
  article,
  story,
  fixtureApi,
  jsonResponse,
  problem,
} from "./fixtures.test-support";
import type { SearchParams } from "./route-state";
const page = (id = String(article.id), query: SearchParams = {}) =>
  OutPage({
    params: Promise.resolve({ id }),
    searchParams: Promise.resolve(query),
  });
beforeEach(() => {
  vi.stubEnv("API_INTERNAL_URL", "http://fixture.test");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
describe("ID-resolved publisher handoff", () => {
  it("reads exactly one typed no-store article from the fixed API origin", async () => {
    const fetch = fixtureApi(() => jsonResponse({ data: article, meta: {} }));
    vi.stubGlobal("fetch", fetch);
    const html = renderToStaticMarkup(await page());
    expect(html).toContain("Continue now");
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch).toHaveBeenCalledWith(
      `http://fixture.test/api/v1/articles/${article.id}`,
      expect.objectContaining({
        cache: "no-store",
        redirect: "error",
        credentials: "omit",
      }),
    );
    expect(metadata).toMatchObject({
      robots: { index: false, follow: false },
      referrer: "no-referrer",
    });
  });
  it.each([
    "0",
    "-1",
    "01",
    "1e2",
    "1.5",
    "9007199254740992",
    "1\n",
    "https://evil.example",
  ])("rejects unsafe ID %j before calling the API", async (rawId) => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    const html = renderToStaticMarkup(await HandoffPage({ rawId, query: {} }));
    expect(html).toContain("Check this page request");
    expect(html).not.toContain("Continue now");
    expect(fetch).not.toHaveBeenCalled();
  });
  it.each(["url", "next", "returnTo", "destination", "cursor"])(
    "rejects %s destination/query input without an API request",
    async (key) => {
      const fetch = vi.fn();
      vi.stubGlobal("fetch", fetch);
      const html = renderToStaticMarkup(
        await page(String(article.id), { [key]: "https://evil.example" }),
      );
      expect(html).not.toContain("evil.example");
      expect(html).not.toContain("Continue now");
      expect(fetch).not.toHaveBeenCalled();
    },
  );
  it("rejects repeated destination parameters", async () => {
    vi.stubGlobal("fetch", vi.fn());
    expect(
      renderToStaticMarkup(
        await page("1", {
          url: ["https://one.example", "https://two.example"],
        }),
      ),
    ).not.toContain("Continue now");
    expect(fetch).not.toHaveBeenCalled();
  });
  it("uses public 404 eligibility for hidden/missing articles", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi(() => problem(404, "not_found")),
    );
    await expect(page()).rejects.toThrow("NEXT_NOT_FOUND");
  });
  it.each([429, 503])(
    "shows Retry-After for API %s without retry loops or redirects",
    async (status) => {
      const fetch = fixtureApi(() =>
        problem(
          status,
          status === 429 ? "rate_limited" : "service_unavailable",
        ),
      );
      vi.stubGlobal("fetch", fetch);
      const html = renderToStaticMarkup(await page());
      expect(html).toContain("try again in 5 seconds");
      expect(html).not.toContain("Continue now");
      expect(fetch).toHaveBeenCalledTimes(1);
    },
  );
  it.each([
    "javascript:alert(1)",
    "data:text/html,hello",
    "https://user:pass@evil.example",
  ])("rejects invalid API destination %s", async (url) => {
    vi.stubGlobal(
      "fetch",
      fixtureApi(() => jsonResponse({ data: { ...article, url }, meta: {} })),
    );
    expect(renderToStaticMarkup(await page())).not.toContain("Continue now");
  });
  it("rejects a valid response for a different article ID", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi(() =>
        jsonResponse({ data: { ...article, id: article.id + 1 }, meta: {} }),
      ),
    );
    expect(renderToStaticMarkup(await page())).not.toContain("Continue now");
  });
  it("handles network failure without a destination", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
    expect(renderToStaticMarkup(await page())).not.toContain("Continue now");
  });
  it("uses the same ID helper for lists, top-story leads, story lead and coverage", () => {
    const now = Date.parse(article.published_at);
    render(
      <>
        <HeadlineList
          id="latest"
          title="Latest"
          articles={[article]}
          now={now}
        />
        <StoryList id="top" title="Top" stories={[story]} now={now} />
        <StoryPage
          state={{
            kind: "ready",
            story: {
              data: { ...story, articles: [article] },
              meta: { has_more: false, next_cursor: null },
            },
            base: "/stories/5",
            now,
            navigation: {
              ok: true,
              value: { data: [], meta: { has_more: false, next_cursor: null } },
            },
          }}
        />
      </>,
    );
    const headlines = screen
      .getAllByRole("link", {
        name: /New report from Oyo/,
      })
      .filter((link) => link.getAttribute("target") === "_blank");
    expect(headlines).toHaveLength(4);
    for (const link of headlines) {
      expect(link).toHaveAttribute("href", `/out/${article.id}`);
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    }
    expect(
      articleHref({ ...article, id: Number.MAX_SAFE_INTEGER + 1 }),
    ).toBeNull();
    expect(articleHref({ ...article, url: "javascript:alert(1)" })).toBeNull();
  });
});
