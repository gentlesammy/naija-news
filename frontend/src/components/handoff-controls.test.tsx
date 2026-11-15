import { act, fireEvent, render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { HandoffControls, HANDOFF_MAX_VISIBLE_MS } from "./handoff-controls";
import { PublisherHandoff, HandoffAdSlot } from "./publisher-handoff";
import { article } from "@/lib/api/fixtures.test-support";
import { replaceWithPublisher } from "@/lib/news/handoff-navigation";
vi.mock("@/lib/news/handoff-navigation", () => ({
  replaceWithPublisher: vi.fn(),
}));
let visibility = "visible";
beforeEach(() => {
  vi.useFakeTimers({
    toFake: [
      "setTimeout",
      "clearTimeout",
      "performance",
      "Date",
      "requestAnimationFrame",
      "cancelAnimationFrame",
    ],
  });
  vi.spyOn(document, "visibilityState", "get").mockImplementation(
    () => visibility as DocumentVisibilityState,
  );
  vi.stubGlobal(
    "performance",
    Object.assign(performance, { getEntriesByType: vi.fn(() => []) }),
  );
  visibility = "visible";
  vi.mocked(replaceWithPublisher).mockClear();
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
const advance = (ms: number) => act(() => vi.advanceTimersByTime(ms));
const changeVisibility = (state: string) => {
  visibility = state;
  fireEvent(document, new Event("visibilitychange"));
};

describe("publisher handoff lifecycle", () => {
  it("renders an immediate same-tab safe Continue link with no JavaScript", () => {
    const html = renderToStaticMarkup(
      <PublisherHandoff article={article} resolvedAt={Date.now()} />,
    );
    expect(html).toContain("Naija<span>News</span>");
    expect(html).toContain(article.title);
    expect(html).toContain(new URL(article.url).hostname);
    expect(html).toContain(`href="${article.url}"`);
    expect(html).toContain('rel="noopener noreferrer"');
    expect(html).not.toContain('target="_blank"');
    expect(html).toContain("<noscript>");
    expect(html).not.toContain("http-equiv");
    expect(html).not.toContain("Advertisement");
    expect(html).not.toMatch(/<(img|svg|iframe|script)\b/);
  });
  it("waits for branding paint and two visible seconds, then replaces once", () => {
    render(
      <HandoffControls destination={article.url} resolvedAt={Date.now()} />,
    );
    advance(32);
    advance(1999);
    expect(replaceWithPublisher).not.toHaveBeenCalled();
    advance(1);
    expect(replaceWithPublisher).toHaveBeenCalledExactlyOnceWith(article.url);
    advance(10000);
    expect(replaceWithPublisher).toHaveBeenCalledTimes(1);
  });
  it("does not charge hidden time and resumes only the remaining visible time", () => {
    render(
      <HandoffControls destination={article.url} resolvedAt={Date.now()} />,
    );
    advance(32);
    advance(700);
    changeVisibility("hidden");
    advance(20000);
    expect(replaceWithPublisher).not.toHaveBeenCalled();
    changeVisibility("visible");
    advance(1200);
    expect(replaceWithPublisher).not.toHaveBeenCalled();
    advance(200);
    expect(replaceWithPublisher).toHaveBeenCalledTimes(1);
  });
  it("starts hidden without a timer and cleans up pending paint on unmount", () => {
    visibility = "hidden";
    const { unmount } = render(
      <HandoffControls destination={article.url} resolvedAt={Date.now()} />,
    );
    advance(10000);
    expect(replaceWithPublisher).not.toHaveBeenCalled();
    changeVisibility("visible");
    unmount();
    advance(10000);
    expect(replaceWithPublisher).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });
  it("cancels permanently without moving keyboard focus", () => {
    render(
      <HandoffControls destination={article.url} resolvedAt={Date.now()} />,
    );
    const stop = screen.getByRole("button", {
      name: "Stop automatic navigation",
    });
    stop.focus();
    fireEvent.click(stop);
    expect(stop).toHaveFocus();
    expect(stop).toHaveAttribute("aria-disabled", "true");
    changeVisibility("hidden");
    changeVisibility("visible");
    advance(10000);
    expect(replaceWithPublisher).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Automatic navigation stopped",
    );
  });
  it("manual continuation cancels the timer even when default navigation is intercepted", () => {
    render(
      <HandoffControls destination={article.url} resolvedAt={Date.now()} />,
    );
    const link = screen.getByRole("link", { name: /Continue now/ });
    link.addEventListener("click", (event) => event.preventDefault());
    fireEvent.click(link);
    advance(10000);
    expect(replaceWithPublisher).not.toHaveBeenCalled();
    expect(link).not.toHaveAttribute("target");
    expect(link).toHaveAttribute("referrerpolicy", "no-referrer");
  });
  it.each(["pagehide", "pageshow"])(
    "does not restart after %s/Back restoration",
    (type) => {
      render(
        <HandoffControls destination={article.url} resolvedAt={Date.now()} />,
      );
      advance(500);
      fireEvent(window, new PageTransitionEvent(type, { persisted: true }));
      changeVisibility("hidden");
      changeVisibility("visible");
      advance(10000);
      expect(replaceWithPublisher).not.toHaveBeenCalled();
      expect(screen.getByRole("status")).toHaveTextContent("stopped");
    },
  );
  it("does not start on a back_forward navigation", () => {
    vi.mocked(performance.getEntriesByType).mockReturnValue([
      { type: "back_forward" } as PerformanceNavigationTiming,
    ]);
    render(
      <HandoffControls destination={article.url} resolvedAt={Date.now()} />,
    );
    advance(10000);
    expect(replaceWithPublisher).not.toHaveBeenCalled();
    expect(
      screen.getByRole("link", { name: /Continue now/ }),
    ).toBeInTheDocument();
  });
  it("cleans up an active timer on unmount and never restarts from old listeners", () => {
    const { unmount } = render(
      <HandoffControls destination={article.url} resolvedAt={Date.now()} />,
    );
    advance(500);
    unmount();
    changeVisibility("visible");
    advance(10000);
    expect(replaceWithPublisher).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });
  it("never enables an unsafe destination", () => {
    const { container } = render(
      <HandoffControls
        destination="javascript:alert(1)"
        resolvedAt={Date.now()}
      />,
    );
    advance(10000);
    expect(container).toBeEmptyDOMElement();
    expect(replaceWithPublisher).not.toHaveBeenCalled();
  });
  it("keeps stale handoffs manual after a long hidden interval or delayed hydration", () => {
    const { unmount } = render(
      <HandoffControls destination={article.url} resolvedAt={Date.now()} />,
    );
    advance(500);
    changeVisibility("hidden");
    advance(61000);
    changeVisibility("visible");
    advance(10000);
    expect(replaceWithPublisher).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent("stopped");
    unmount();
    render(
      <HandoffControls
        destination={article.url}
        resolvedAt={Date.now() - 61000}
      />,
    );
    advance(10000);
    expect(replaceWithPublisher).not.toHaveBeenCalled();
    expect(
      screen.getByRole("link", { name: /Continue now/ }),
    ).toBeInTheDocument();
  });
  it("keeps the optional ad boundary collapsed and independent of the bounded timer", () => {
    expect(renderToStaticMarkup(<HandoffAdSlot />)).toBe("");
    render(
      <>
        <HandoffAdSlot content={<p>Future fixture creative</p>} />
        <HandoffControls destination={article.url} resolvedAt={Date.now()} />
      </>,
    );
    expect(
      screen.getByRole("complementary", { name: "Advertisement" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: /Continue now/ }),
    ).toBeInTheDocument();
    expect(HANDOFF_MAX_VISIBLE_MS).toBe(5000);
    advance(32 + 2000);
    expect(replaceWithPublisher).toHaveBeenCalledTimes(1);
  });
});
