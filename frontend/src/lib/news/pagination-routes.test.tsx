import { render, screen, within } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
vi.mock("server-only", () => ({}));
vi.mock("next/server", () => ({ connection: async () => undefined }));
import Home from "@/app/(public)/page";
import {
  article,
  story,
  fixtureApi,
  jsonResponse,
  problem,
} from "./fixtures.test-support";
beforeEach(() => vi.stubEnv("API_INTERNAL_URL", "http://fixture.test"));
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});
function transport(fail?: "articles" | "stories") {
  const fetch = fixtureApi((url) => {
    if (url.pathname === "/api/v1/articles")
      return fail === "articles"
        ? problem(400, "invalid_cursor")
        : jsonResponse({
            data: [article],
            meta: {
              has_more: true,
              next_cursor: "articles-next",
              updates_version: "baseline",
            },
          });
    if (url.pathname === "/api/v1/stories")
      return fail === "stories"
        ? problem(400, "invalid_cursor")
        : jsonResponse({
            data: [story],
            meta: { has_more: true, next_cursor: "stories-next" },
          });
    return undefined;
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
const query = { cursor: "articles-current", stories_cursor: "stories-current" };
describe("independent feed cursor routes", () => {
  it("server-renders both endpoint cursors into separate reads and preserves the other section in links", async () => {
    const fetch = transport();
    render(await Home({ searchParams: Promise.resolve(query) }));
    const requests = fetch.mock.calls.map(([url]) => new URL(String(url)));
    expect(
      requests
        .find((url) => url.pathname === "/api/v1/articles")
        ?.searchParams.get("cursor"),
    ).toBe("articles-current");
    expect(
      requests
        .find((url) => url.pathname === "/api/v1/stories")
        ?.searchParams.get("cursor"),
    ).toBe("stories-current");
    const stories = screen.getByRole("navigation", {
      name: "Top stories pages",
    });
    const latest = screen.getByRole("navigation", {
      name: "Latest headlines pages",
    });
    expect(
      within(stories).getByRole("link", { name: "Next page" }),
    ).toHaveAttribute(
      "href",
      "/?cursor=articles-current&stories_cursor=stories-next",
    );
    expect(
      within(latest).getByRole("link", { name: "Next page" }),
    ).toHaveAttribute(
      "href",
      "/?stories_cursor=stories-current&cursor=articles-next",
    );
    expect(requests).toHaveLength(3);
  });
  it.each(["articles", "stories"] as const)(
    "restarts only the expired %s cursor without replacing the healthy section",
    async (failure) => {
      transport(failure);
      render(await Home({ searchParams: Promise.resolve(query) }));
      expect(
        screen.getByRole("link", { name: "Restart from the first page" }),
      ).toHaveAttribute(
        "href",
        failure === "articles"
          ? "/?stories_cursor=stories-current"
          : "/?cursor=articles-current",
      );
      expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(1);
    },
  );
  it("keeps independent next links and all initial content without JavaScript", async () => {
    transport();
    const html = renderToStaticMarkup(
      await Home({ searchParams: Promise.resolve(query) }),
    );
    expect(html).toContain("New report from Oyo");
    expect(html).toContain("stories_cursor=stories-next");
    expect(html).toContain("cursor=articles-next");
    expect(html).not.toContain("Load more");
  });
});
