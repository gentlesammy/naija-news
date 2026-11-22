import { render, screen, within } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
vi.mock("server-only", () => ({}));
vi.mock("next/server", () => ({ connection: async () => undefined }));
vi.mock("next/navigation", () => ({
  notFound: () => {
    throw new Error("NEXT_NOT_FOUND");
  },
}));
import Home, { generateMetadata as homeMetadata } from "@/app/(public)/page";
import CategoryPage, {
  generateMetadata as categoryMetadata,
} from "@/app/(public)/categories/[slug]/page";
import TagPage from "@/app/(public)/tags/[slug]/page";
import PublisherPage, {
  generateMetadata as publisherMetadata,
} from "@/app/(public)/publishers/[slug]/page";
import StoryPage, {
  generateMetadata as storyMetadata,
} from "@/app/(public)/stories/[id]/page";
import {
  fixtureApi,
  jsonResponse,
  problem,
  category,
  article,
  story,
  pageMeta,
} from "@/lib/news/fixtures.test-support";

const query = (cursor?: string) => Promise.resolve(cursor ? { cursor } : {});
const slugParams = (slug: string) => Promise.resolve({ slug });
const idParams = (id: string) => Promise.resolve({ id });
beforeEach(() => {
  vi.stubEnv("API_INTERNAL_URL", "http://fixture.test");
  vi.stubEnv("SITE_URL", "https://news.example");
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe("server-rendered news routes", () => {
  it("shows exhausted coverage distinctly from a missing story", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi((url) =>
        url.pathname === "/api/v1/stories/5"
          ? jsonResponse({ data: { ...story, articles: [] }, meta: pageMeta })
          : undefined,
      ),
    );
    render(
      await StoryPage({
        params: idParams("5"),
        searchParams: query("last-page"),
      }),
    );
    expect(
      screen.getByText("No reports on this coverage page"),
    ).toBeInTheDocument();
    expect(screen.getByText("4 outlets reporting")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Back to the first page" }),
    ).toHaveAttribute("href", "/stories/5");
    expect(screen.queryByRole("link", { name: "Next page" })).toBeNull();
  });
  it("keeps ranked stories when the latest-article cursor expires", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi((url) =>
        url.pathname === "/api/v1/articles"
          ? problem(400, "invalid_cursor")
          : undefined,
      ),
    );
    render(
      await CategoryPage({
        params: slugParams("politics"),
        searchParams: query("expired"),
      }),
    );
    expect(
      screen.getByRole("link", { name: /Compare 4 outlets/ }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Restart from the first page" }),
    ).toHaveAttribute("href", "/categories/politics");
    expect(screen.queryByText("No headlines yet")).toBeNull();
  });

  it("renders ranked top stories before latest headlines with real publisher/category/tag navigation", async () => {
    const fetch = fixtureApi();
    vi.stubGlobal("fetch", fetch);
    const { container } = render(await Home({ searchParams: query() }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Nigerian news",
    );
    expect(
      screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent),
    ).toEqual(["Top stories", "Latest headlines"]);
    expect(screen.getAllByRole("link", { name: "Punch" })[0]).toHaveAttribute(
      "href",
      "/publishers/punch",
    );
    expect(screen.getAllByRole("link", { name: "Oyo" })[0]).toHaveAttribute(
      "href",
      "/tags/oyo",
    );
    expect(
      screen.getByRole("navigation", { name: "News categories" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Compare 4 outlets/ }),
    ).toHaveAttribute("href", "/stories/5");
    expect(container.querySelector("img,script,svg,canvas")).toBeNull();
    expect(fetch).toHaveBeenCalledTimes(3);
  });
  it.each([
    ["category", "politics"],
    ["tag", "oyo"],
  ])(
    "applies %s to both sections and preserves a backend-selected story with a different lead category",
    async (kind, slug) => {
      const fetch = fixtureApi((url) =>
        url.pathname === "/api/v1/stories"
          ? jsonResponse({
              data: [
                {
                  ...story,
                  lead_article: {
                    ...article,
                    title: "Lead selected by the API",
                    categories: [
                      { ...category, slug: "business", name: "Business" },
                    ],
                    tags: [],
                  },
                },
              ],
              meta: pageMeta,
            })
          : undefined,
      );
      vi.stubGlobal("fetch", fetch);
      const Page = kind === "category" ? CategoryPage : TagPage;
      render(await Page({ params: slugParams(slug), searchParams: query() }));
      expect(
        screen.getByRole("link", {
          name: "Lead selected by the API (opens publisher in a new tab)",
        }),
      ).toBeInTheDocument();
      for (const section of ["articles", "stories"]) {
        const url = fetch.mock.calls
          .map(([url]) => new URL(String(url)))
          .find((url) => url.pathname.endsWith(`/${section}`))!;
        expect(url.searchParams.get(kind)).toBe(slug);
      }
    },
  );
  it("keeps latest headlines visible if top stories fail and marks partial metadata noindex", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi((url) =>
        url.pathname === "/api/v1/stories"
          ? problem(503, "service_unavailable")
          : undefined,
      ),
    );
    render(await Home({ searchParams: query() }));
    const latest = screen.getByRole("region", { name: "Latest headlines" });
    expect(
      within(latest).getByRole("link", { name: /New report from Oyo/ }),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("region", { name: "Top stories" })).getByRole(
        "status",
      ),
    ).toHaveTextContent("try again in 5 seconds");
    expect(await homeMetadata({ searchParams: query() })).toMatchObject({
      robots: { index: false },
    });
  });
  it("keeps top stories visible if latest fails and never substitutes an empty list", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi((url) =>
        url.pathname === "/api/v1/articles"
          ? problem(429, "rate_limited")
          : undefined,
      ),
    );
    render(await Home({ searchParams: query() }));
    expect(
      screen.getByRole("link", { name: /Compare 4 outlets/ }),
    ).toBeInTheDocument();
    expect(screen.queryByText("No headlines yet")).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent(
      "try again in 5 seconds",
    );
  });
  it("distinguishes valid empty lists and a wholly unavailable feed", async () => {
    const fetch = fixtureApi((url) =>
      ["/api/v1/articles", "/api/v1/stories"].includes(url.pathname)
        ? jsonResponse({
            data: [],
            meta: {
              ...pageMeta,
              ...(url.pathname.endsWith("articles")
                ? { updates_version: "baseline" }
                : {}),
            },
          })
        : undefined,
    );
    vi.stubGlobal("fetch", fetch);
    const { unmount } = render(await Home({ searchParams: query() }));
    expect(screen.getByText("No headlines yet")).toBeInTheDocument();
    expect(screen.getByText("No top stories yet")).toBeInTheDocument();
    expect(await homeMetadata({ searchParams: query() })).toMatchObject({
      robots: { index: true },
    });
    unmount();
    vi.stubGlobal(
      "fetch",
      fixtureApi(() => problem(503, "service_unavailable")),
    );
    render(await Home({ searchParams: query() }));
    expect(screen.getAllByRole("status")).toHaveLength(2);
    expect(await homeMetadata({ searchParams: query() })).toMatchObject({
      title: "News unavailable | NaijaNews",
      robots: { index: false },
    });
  });
  it("can render valid news even if navigation discovery fails", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi((url) =>
        url.pathname === "/api/v1/categories"
          ? problem(503, "service_unavailable")
          : undefined,
      ),
    );
    render(await Home({ searchParams: query() }));
    expect(
      screen.getByRole("complementary", {
        name: "Category navigation unavailable",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole("link", {
        name: "New report from Oyo (opens publisher in a new tab)",
      }),
    ).toHaveLength(2);
  });
  it("returns resource 404 only after category exhaustion or explicit tag/publisher absence", async () => {
    vi.stubGlobal("fetch", fixtureApi());
    expect(
      await categoryMetadata({
        params: slugParams("absent"),
        searchParams: query(),
      }),
    ).toMatchObject({
      title: "Page not found | NaijaNews",
      robots: { index: false },
    });
    for (const Page of [CategoryPage, TagPage, PublisherPage]) {
      const element = await Page({
        params: slugParams("inactive"),
        searchParams: query(),
      });
      expect(() => renderToStaticMarkup(element)).toThrow("NEXT_NOT_FOUND");
    }
  });
  it("shows lookup failure rather than a 404 for a broken category traversal", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi(() => problem(400, "invalid_cursor")),
    );
    render(
      await CategoryPage({
        params: slugParams("politics"),
        searchParams: query(),
      }),
    );
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "News unavailable",
    );
    expect(
      await categoryMetadata({
        params: slugParams("politics"),
        searchParams: query(),
      }),
    ).toMatchObject({ robots: { index: false } });
  });
  it("does not fetch for unknown or repeated URL filters", async () => {
    const fetch = fixtureApi();
    vi.stubGlobal("fetch", fetch);
    render(
      await Home({
        searchParams: Promise.resolve({ cursor: ["a", "b"], sort: "rank" }),
      }),
    );
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Check this page request",
    );
    expect(fetch).not.toHaveBeenCalled();
  });
  it("provides an ordinary encoded continuation link and a safe restart without JavaScript", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi((url) =>
        url.pathname === "/api/v1/articles"
          ? jsonResponse({
              data: [article],
              meta: {
                has_more: true,
                next_cursor: "opaque+/=&cursor",
                updates_version: "baseline",
              },
            })
          : undefined,
      ),
    );
    const html = renderToStaticMarkup(
      await CategoryPage({
        params: slugParams("politics"),
        searchParams: query("previous"),
      }),
    );
    expect(html).toContain(
      'href="/categories/politics?cursor=opaque%2B%2F%3D%26cursor"',
    );
    expect(html).toContain("Back to the first page");
    expect(html).toContain("Top stories");
    expect(html).toContain("New report from Oyo");
    const meta = await categoryMetadata({
      params: slugParams("politics"),
      searchParams: query("previous"),
    });
    expect(meta.alternates).toEqual({
      canonical: "https://news.example/categories/politics",
    });
  });
  it("shows publisher metadata and filters only its articles without inventing a story filter", async () => {
    const fetch = fixtureApi();
    vi.stubGlobal("fetch", fetch);
    render(
      await PublisherPage({
        params: slugParams("punch"),
        searchParams: query(),
      }),
    );
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Punch news",
    );
    expect(screen.getByRole("link", { name: /Visit Punch/ })).toHaveAttribute(
      "rel",
      "noopener noreferrer",
    );
    const urls = fetch.mock.calls.map(([url]) => new URL(String(url)));
    expect(
      urls
        .find((url) => url.pathname.endsWith("articles"))
        ?.searchParams.get("publisher"),
    ).toBe("punch");
    expect(urls.some((url) => url.pathname.endsWith("stories"))).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(
      await publisherMetadata({
        params: slugParams("punch"),
        searchParams: query(),
      }),
    ).toMatchObject({
      alternates: { canonical: "https://news.example/publishers/punch" },
    });
  });
  it("shows total story outlets and all coverage through three ordinary pages", async () => {
    const fetch = fixtureApi();
    vi.stubGlobal("fetch", fetch);
    const first = render(
      await StoryPage({ params: idParams("5"), searchParams: query() }),
    );
    expect(screen.getByText("4 outlets reporting")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Next page" })).toHaveAttribute(
      "href",
      "/stories/5?cursor=story5-page2",
    );
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(20);
    first.unmount();
    const second = render(
      await StoryPage({
        params: idParams("5"),
        searchParams: query("story5-page2"),
      }),
    );
    expect(
      screen.getByRole("link", { name: /Coverage report 21 / }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Next page" })).toHaveAttribute(
      "href",
      "/stories/5?cursor=story5-page3",
    );
    second.unmount();
    render(
      await StoryPage({
        params: idParams("5"),
        searchParams: query("story5-page3"),
      }),
    );
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(5);
    expect(screen.queryByRole("link", { name: "Next page" })).toBeNull();
    expect(screen.getByText("End of this list")).toBeInTheDocument();
  });
  it("offers restart for a wrong-story cursor without fetching or mixing another traversal", async () => {
    vi.stubGlobal("fetch", fixtureApi());
    render(
      await StoryPage({
        params: idParams("5"),
        searchParams: query("story6-page2"),
      }),
    );
    expect(
      screen.getByRole("link", { name: "Restart from the first page" }),
    ).toHaveAttribute("href", "/stories/5");
    expect(screen.queryByRole("heading", { level: 3 })).toBeNull();
    expect(
      await storyMetadata({
        params: idParams("5"),
        searchParams: query("story6-page2"),
      }),
    ).toMatchObject({ robots: { index: false } });
  });
  it("distinguishes missing story, empty coverage, and unsafe IDs", async () => {
    vi.stubGlobal("fetch", fixtureApi());
    expect(
      await storyMetadata({ params: idParams("6"), searchParams: query() }),
    ).toMatchObject({
      title: "Page not found | NaijaNews",
      robots: { index: false },
    });
    const fetch = fixtureApi();
    vi.stubGlobal("fetch", fetch);
    render(
      await StoryPage({
        params: idParams("9007199254740992"),
        searchParams: query(),
      }),
    );
    expect(screen.getByRole("status")).toHaveTextContent(
      "temporarily unavailable",
    );
    expect(fetch).not.toHaveBeenCalled();
  });
  it("does not display publisher-origin image assets or raw feed HTML", async () => {
    vi.stubGlobal(
      "fetch",
      fixtureApi((url) =>
        url.pathname === "/api/v1/articles"
          ? jsonResponse({
              data: [
                {
                  ...article,
                  title: "<script>unsafe</script>",
                  summary: "<b>Text</b>",
                },
              ],
              meta: { ...pageMeta, updates_version: "baseline" },
            })
          : undefined,
      ),
    );
    const html = renderToStaticMarkup(await Home({ searchParams: query() }));
    expect(html).toContain("&lt;script&gt;unsafe&lt;/script&gt;");
    expect(html).not.toContain("<script>");
    expect(html).not.toMatch(/<img|<svg|<canvas/);
  });
});
