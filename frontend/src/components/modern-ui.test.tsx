import { render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import fs from "node:fs";
import path from "node:path";
import { Brand, BrandMark } from "./brand";
import { PublicShell } from "./public-shell";
import { HeadlineList, StoryList } from "./headline-list";
import { PageIntro } from "./page-intro";
import { article, story, category } from "@/lib/api/fixtures.test-support";

const now = Date.parse(article.published_at);
describe("modern public UI", () => {
  it("renders the original brand without a remote asset or redundant spoken mark", () => {
    const { container } = render(<Brand />);
    expect(screen.getByText("NN")).toHaveAttribute("aria-hidden", "true");
    expect(container.textContent).toContain("NaijaNews");
    expect(screen.getByText("Every angle. One place.")).toBeInTheDocument();
    expect(container.querySelector("img,svg,canvas,iframe,[src]")).toBeNull();
  });
  it("can expose an informative standalone mark on the later handoff page", () => {
    render(<BrandMark decorative={false} />);
    expect(screen.getByRole("img", { name: "NaijaNews" })).toHaveTextContent(
      "NN",
    );
  });
  it("provides working news navigation including the implemented search route", () => {
    render(
      <PublicShell categories={[category]}>
        <h1>News</h1>
        <h2 id="top-stories">Top stories</h2>
        <h2 id="latest">Latest headlines</h2>
      </PublicShell>,
    );
    const navigation = screen.getByRole("navigation", {
      name: "Primary navigation",
    });
    expect(
      screen.getByRole("link", {
        name: /Naija.*News.*Every angle\. One place\./,
      }),
    ).toHaveAttribute("href", "/");
    expect(
      [...navigation.querySelectorAll("a")].map((link) =>
        link.getAttribute("href"),
      ),
    ).toEqual(["/", "/#top-stories", "/search", "/#latest"]);
    expect(screen.getByRole("link", { name: "Search" })).toHaveAttribute(
      "href",
      "/search",
    );
    expect(screen.getByRole("link", { name: "Back to top" })).toHaveAttribute(
      "href",
      "#site-top",
    );
    expect(screen.getByRole("banner")).toHaveAttribute("id", "site-top");
  });
  it("preserves API story order and count rather than inventing featured data", () => {
    const later = {
      ...story,
      id: 6,
      score: 999,
      publisher_count: 1,
      lead_article: { ...article, title: "Second API story" },
    };
    render(
      <StoryList
        id="top"
        title="Top stories"
        stories={[story, later]}
        now={now}
      />,
    );
    expect(
      screen
        .getAllByRole("heading", { level: 3 })
        .map((heading) => heading.textContent),
    ).toEqual([
      expect.stringContaining(article.title),
      expect.stringContaining("Second API story"),
    ]);
    expect(
      screen.getByRole("link", { name: /Compare 1 outlet\s*:/ }),
    ).toHaveAttribute("href", "/stories/6");
  });
  it("renders long Unicode/plain-text content with fallback icons and an honest page count", () => {
    const title =
      "\u1ecc\u0300y\u1ecd\u0301 " +
      "longheadline".repeat(12) +
      " <script>text</script>";
    const html = renderToStaticMarkup(
      <>
        <PageIntro eyebrow="YOUR TOPIC BRIEFING" title="Politics news" />
        <HeadlineList
          id="latest"
          title="Latest headlines"
          articles={[{ ...article, title, categories: [] }]}
          now={now}
        />
      </>,
    );
    expect(html).toContain("1 on this page");
    expect(html).toContain("NN");
    expect(html).toContain("&lt;script&gt;text&lt;/script&gt;");
    expect(html).not.toMatch(/<script|<img|<svg/);
  });
  it("keeps actual text/background and focus token pairs above AA contrast", () => {
    const css = fs.readFileSync(path.resolve("src/app/globals.css"), "utf8");
    const tokens = Object.fromEntries(
      [...css.matchAll(/--([a-z-]+):\s*(#[0-9a-f]{6})/g)].map((match) => [
        match[1],
        match[2],
      ]),
    );
    function luminance(hex: string) {
      const channels = hex
        .slice(1)
        .match(/../g)!
        .map((value) => parseInt(value, 16) / 255)
        .map((value) =>
          value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4,
        );
      return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722;
    }
    for (const [foreground, background] of [
      ["ink", "paper"],
      ["muted", "surface"],
      ["muted", "soft"],
      ["green", "surface"],
      ["surface", "forest"],
      ["mint", "forest"],
      ["green", "paper"],
    ]) {
      const values = [
        luminance(tokens[foreground]),
        luminance(tokens[background]),
      ].sort((a, b) => b - a);
      expect(
        (values[0] + 0.05) / (values[1] + 0.05),
        `${foreground}/${background}`,
      ).toBeGreaterThanOrEqual(4.5);
    }
    expect(css).not.toMatch(/url\(\s*["']?https?:/i);
    expect(css).toContain(
      "/fonts/plus-jakarta-sans/PlusJakartaSans-Variable.ttf",
    );
  });
});
