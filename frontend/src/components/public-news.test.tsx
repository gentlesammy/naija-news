import { fireEvent, render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { PublicShell } from "./public-shell";
import { HeadlineList, StoryList } from "./headline-list";
import { LoadingState, EmptyState, UnavailableState } from "./news-states";
import { PublishedTime } from "./published-time";
import ErrorPage from "@/app/(public)/error";
import { article, category, story } from "@/lib/api/fixtures.test-support";
const now = Date.parse(article.published_at) + 60000;

describe("public shell and shared news components", () => {
  it("provides landmarks, skip navigation, category labels and current page", () => {
    render(
      <PublicShell categories={[category]} activePath="/categories/politics">
        <h1>Politics headlines</h1>
      </PublicShell>,
    );
    expect(
      screen.getByRole("link", { name: "Skip to news content" }),
    ).toHaveAttribute("href", "#main-content");
    expect(screen.getByRole("main")).toHaveAttribute("id", "main-content");
    expect(screen.getByRole("main")).toHaveAttribute("tabindex", "-1");
    expect(
      screen.getByRole("navigation", { name: "Primary navigation" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("navigation", { name: "News categories" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Politics" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(
      screen.getByRole("link", { name: "Latest headlines" }),
    ).toHaveAttribute("href", "/#latest");
    expect(screen.getByRole("contentinfo")).toHaveTextContent(
      "Read each report at its source",
    );
  });
  it("shows publisher, category letters, relative/absolute time and safe outbound link", () => {
    const { container } = render(
      <HeadlineList
        id="latest"
        title="Latest headlines"
        articles={[article]}
        now={now}
      />,
    );
    const link = screen.getByRole("link", { name: /New report from Oyo/ });
    expect(link).toHaveAttribute("href", `/out/${article.id}`);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("Punch")).toBeInTheDocument();
    expect(screen.getByText("Politics")).toBeInTheDocument();
    expect(screen.getByText("PO")).toHaveAttribute("aria-hidden", "true");
    expect(container.querySelector("time")).toHaveAttribute(
      "datetime",
      "2026-11-14T12:00:00.000Z",
    );
    expect(screen.getByText(/14 Nov 2026, 13:00 WAT/)).toBeInTheDocument();
    expect(container.querySelector("img,svg,canvas,[src]")).toBeNull();
  });
  it("renders escaped feed content on the server and disables unsafe links defensively", () => {
    const malicious = {
      ...article,
      title: "<script>alert(1)</script>",
      summary: "<b>Plain text</b>",
      url: "javascript:alert(1)",
      categories: [],
    };
    const html = renderToStaticMarkup(
      <HeadlineList
        id="latest"
        title="Latest"
        articles={[malicious]}
        now={now}
      />,
    );
    expect(html).toContain("&lt;script&gt;");
    expect(html).toContain("&lt;b&gt;Plain text&lt;/b&gt;");
    expect(html).not.toContain("javascript:");
    expect(html).not.toContain("<script>");
    expect(html).toContain("NN");
  });
  it("uses the total publisher count, even when no preview outlets were included", () => {
    render(
      <StoryList id="top" title="Top stories" stories={[story]} now={now} />,
    );
    expect(
      screen.getByRole("link", { name: /Compare 4 outlets/ }),
    ).toHaveAttribute("href", "/stories/5");
  });
  it("distinguishes empty lists, loading and dependency failure", () => {
    const { rerender } = render(
      <HeadlineList id="latest" title="Latest" articles={[]} now={now} />,
    );
    expect(screen.getByText("No headlines yet")).toBeInTheDocument();
    rerender(<StoryList id="top" title="Top" stories={[]} now={now} />);
    expect(screen.getByText("No top stories yet")).toBeInTheDocument();
    rerender(<LoadingState />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading headlines");
    rerender(<UnavailableState retryAfterSeconds={5} />);
    expect(screen.getByRole("status")).toHaveTextContent(
      "try again in 5 seconds",
    );
    rerender(
      <EmptyState title="No matching reports">
        Try a different filter.
      </EmptyState>,
    );
    expect(screen.getByText("Try a different filter.")).toBeInTheDocument();
  });
  it("keeps an explicit shared time snapshot across server and client rendering", () => {
    const first = renderToStaticMarkup(
      <PublishedTime publishedAt={article.published_at} now={now} />,
    );
    const second = renderToStaticMarkup(
      <PublishedTime publishedAt={article.published_at} now={now} />,
    );
    expect(first).toBe(second);
    render(<PublishedTime publishedAt="invalid" now={now} />);
    expect(
      screen.getByText("Publication time unavailable"),
    ).toBeInTheDocument();
  });
  it("retries errors through the labelled reset button without rendering error details", () => {
    const reset = vi.fn();
    render(<ErrorPage reset={reset} />);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(reset).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("status")).toHaveTextContent(
      "News is temporarily unavailable",
    );
  });
});
