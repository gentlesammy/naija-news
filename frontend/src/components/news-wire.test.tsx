import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { renderToStaticMarkup, renderToString } from "react-dom/server";
import { hydrateRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { createHash } from "node:crypto";
import { FeedDensity } from "./feed-density";
import { CategoryNavigation } from "./public-shell";
import { HeadlineList, StoryList } from "./headline-list";
import { PageIntro } from "./page-intro";
import {
  article,
  category,
  publisher,
  story,
} from "@/lib/api/fixtures.test-support";
const now = Date.parse(article.published_at);
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
const rows = (
  <HeadlineList
    id="latest"
    title="Latest headlines"
    articles={[article, { ...article, id: 10, title: "Second report" }]}
    now={now}
  />
);

describe("news-wire presentation", () => {
  it("server-renders the readable Cosy default with real links and no inert controls", () => {
    const html = renderToStaticMarkup(<FeedDensity>{rows}</FeedDensity>);
    expect(html).toContain('data-density="cosy"');
    expect(html).toContain("Reading density: Cosy");
    expect(html).toContain(article.title);
    expect(html).toContain(`href="/out/${article.id}"`);
    expect(html).not.toContain("<button");
    expect(html).not.toContain("<script");
  });
  it("changes spacing without replacing rows, reordering reports, fetching or storing anything", () => {
    const fetch = vi.fn(() => {
      throw new Error("No data requests for density");
    });
    vi.stubGlobal("fetch", fetch);
    const storage = vi
      .spyOn(Storage.prototype, "setItem")
      .mockImplementation(() => {
        throw new Error("Storage blocked");
      });
    const { container } = render(<FeedDensity>{rows}</FeedDensity>);
    const originalRows = [...container.querySelectorAll(".headline-row")];
    const group = screen.getByRole("group", { name: "Reading density" });
    for (const name of ["Compact", "Comfortable", "Cosy"]) {
      const button = within(group).getByRole("button", { name });
      button.focus();
      fireEvent.click(button);
      expect(button).toHaveFocus();
      expect(button).toHaveAttribute("type", "button");
      expect(button).toHaveAttribute("aria-pressed", "true");
      expect(container.querySelector(".density-feed")).toHaveAttribute(
        "data-density",
        name.toLowerCase(),
      );
      expect(
        within(group).getAllByRole("button", { pressed: true }),
      ).toHaveLength(1);
      const currentRows = [...container.querySelectorAll(".headline-row")];
      currentRows.forEach((row, index) =>
        expect(row).toBe(originalRows[index]),
      );
      expect(
        screen
          .getAllByRole("heading", { level: 3 })
          .map((item) => item.textContent),
      ).toEqual([
        expect.stringContaining(article.title),
        expect.stringContaining("Second report"),
      ]);
    }
    expect(fetch).not.toHaveBeenCalled();
    expect(storage).not.toHaveBeenCalled();
  });
  it("hydrates from the server default before enabling the density controls", async () => {
    const error = vi
      .spyOn(console, "error")
      .mockImplementation(() => undefined);
    const element = <FeedDensity>{rows}</FeedDensity>;
    const container = document.createElement("div");
    document.body.append(container);
    container.innerHTML = renderToString(element);
    expect(container.querySelector("button")).toBeNull();
    let root: ReturnType<typeof hydrateRoot> | undefined;
    await act(async () => {
      root = hydrateRoot(container, element);
    });
    expect(
      within(container).getByRole("button", { name: "Cosy" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(container.querySelector(".density-feed")).toHaveAttribute(
      "data-density",
      "cosy",
    );
    expect(error).not.toHaveBeenCalled();
    await act(async () => root?.unmount());
    container.remove();
  });
  it("uses actual category routes plus the ranked-feed anchor, without fabricated topics", () => {
    render(
      <CategoryNavigation
        categories={[
          { ...category, slug: "top-stories", name: "Top Stories" },
          category,
        ]}
        activePath="/categories/politics"
      />,
    );
    const nav = screen.getByRole("navigation", { name: "News categories" });
    expect(nav).toHaveAttribute("tabindex", "0");
    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.getAttribute("href")),
    ).toEqual(["/#top-stories", "/categories/politics"]);
    expect(within(nav).getByRole("link", { name: "Politics" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(nav).queryByText("NPFL")).toBeNull();
    expect(within(nav).queryByText("Super Eagles")).toBeNull();
  });
  it("shows actual indented publisher identities without inventing coverage headlines or counts", () => {
    const other = {
      ...publisher,
      id: 12,
      name: "Another outlet",
      slug: "another-outlet",
    };
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    render(
      <StoryList
        id="top"
        title="Top stories"
        stories={[{ ...story, other_outlets: [publisher, other, other] }]}
        now={now}
      />,
    );
    const sources = screen.getByRole("list", {
      name: `Other publishers reporting: ${article.title}`,
    });
    expect(within(sources).getAllByRole("link")).toHaveLength(1);
    expect(
      within(sources).getByRole("link", { name: "Another outlet" }),
    ).toHaveAttribute("href", "/publishers/another-outlet");
    expect(
      screen.getByRole("link", { name: /Compare 4 outlets/ }),
    ).toHaveAttribute("href", "/stories/5");
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(1);
    expect(fetch).not.toHaveBeenCalled();
  });
  it("does not fabricate sub-sources when the bounded preview has none", () => {
    render(<StoryList id="top" title="Top" stories={[story]} now={now} />);
    expect(screen.queryByText("Also reporting")).toBeNull();
    expect(
      screen.getByRole("link", { name: /Compare 4 outlets/ }),
    ).toBeInTheDocument();
  });
  it("replaces decorative hero panels with a compact semantic introduction", () => {
    const { container } = render(
      <PageIntro
        eyebrow="TOPIC BRIEFING"
        title="Politics news"
        description="Latest reports."
      />,
    );
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      "Politics news",
    );
    expect(container.querySelector("aside, .intro-note")).toBeNull();
  });
  it("defines the exact news-wire palette, density spacing, local typography and flat layout", () => {
    const css = fs.readFileSync(path.resolve("src/app/globals.css"), "utf8");
    for (const value of [
      "#faf9f6",
      "#ffffff",
      "#111827",
      "#6b7280",
      "#006b3f",
      "#b91c1c",
    ])
      expect(css).toContain(value);
    expect(css).toMatch(/\.headline-title a:visited/);
    expect(css).toContain("font-variant-numeric: tabular-nums");
    expect(css).toContain("overflow-x: auto");
    expect(css).toContain("line-height: 1.35");
    for (const value of ["compact", "cosy", "comfortable"])
      expect(css).toContain(`data-density="${value}"`);
    expect(css).not.toMatch(
      /box-shadow|text-shadow|backdrop-filter|linear-gradient|font-editorial|story-card|intro-note/,
    );
    expect(css).not.toMatch(/url\(\s*["']?https?:/);
  });
  it("bundles the original licensed font at the recorded source hash", () => {
    const directory = path.resolve("public/fonts/plus-jakarta-sans");
    const source = JSON.parse(
      fs.readFileSync(path.join(directory, "source.json"), "utf8"),
    ) as { revision: string; files: Record<string, { sha256: string }> };
    expect(source.revision).toMatch(/^[a-f0-9]{40}$/);
    for (const [filename, metadata] of Object.entries(source.files))
      expect(
        createHash("sha256")
          .update(fs.readFileSync(path.join(directory, filename)))
          .digest("hex"),
      ).toBe(metadata.sha256);
    expect(fs.readFileSync(path.join(directory, "OFL.txt"), "utf8")).toContain(
      "SIL OPEN FONT LICENSE Version 1.1",
    );
    const layout = fs.readFileSync(path.resolve("src/app/layout.tsx"), "utf8");
    expect(layout).toContain('rel="preload"');
    expect(layout).toContain('as="font"');
  });
});
