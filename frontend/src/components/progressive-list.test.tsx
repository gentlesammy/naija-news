import { act, fireEvent, render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ProgressiveList } from "./progressive-list";
import { PublisherPicker } from "./publisher-picker";
import { article, story, pageMeta } from "@/lib/api/fixtures.test-support";
import type { ListPage, ListScope } from "@/lib/news/pagination";
const now = Date.parse(article.published_at);
let epoch = Date.UTC(2035, 0, 1);
beforeEach(() => {
  epoch += 86400000;
  vi.useFakeTimers();
  vi.setSystemTime(epoch);
  vi.stubEnv("NEXT_PUBLIC_API_URL", "http://public.fixture");
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
const more = (cursor: string) => ({ has_more: true, next_cursor: cursor });
const initial: ListPage = {
  kind: "articles",
  data: [article],
  meta: more("page2"),
};
const scope: ListScope = { kind: "articles", query: { category: "politics" } };
const props = {
  initial,
  scope,
  base: "/categories/politics",
  id: "latest",
  title: "Latest headlines",
  now,
};
const json = (
  value: unknown,
  status = 200,
  headers: Record<string, string> = {},
) =>
  new Response(JSON.stringify(value), {
    status,
    headers: {
      "content-type":
        status === 200 ? "application/json" : "application/problem+json",
      ...headers,
    },
  });
const articles = (ids: number[], next?: string) =>
  json({
    data: ids.map((id) => ({
      ...article,
      id,
      title: id === article.id ? article.title : "Report " + id,
    })),
    meta: {
      ...(next ? more(next) : pageMeta),
      updates_version: "not-a-new-feed-baseline",
    },
  });
const click = async () => {
  fireEvent.click(screen.getByRole("button", { name: "Load more" }));
  await act(async () => undefined);
};
const advance = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
describe("bounded progressive lists", () => {
  it("server-renders core reports and ordinary navigation without an inert load button", () => {
    const html = renderToStaticMarkup(<ProgressiveList {...props} />);
    expect(html).toContain(article.title);
    expect(html).toContain('href="/out/4"');
    expect(html).toContain("Next page");
    expect(html).toContain("cursor=page2");
    expect(html).not.toContain("<button");
  });
  it("suppresses rapid duplicate clicks, appends unique rows and retains row/button focus", async () => {
    let resolve!: (value: Response) => void;
    const fetch = vi.fn<typeof globalThis.fetch>(
      () =>
        new Promise<Response>((done) => {
          resolve = done;
        }),
    );
    vi.stubGlobal("fetch", fetch);
    const { container } = render(<ProgressiveList {...props} />);
    const row = container.querySelector(".headline-row");
    const button = screen.getByRole("button", { name: "Load more" });
    button.focus();
    fireEvent.click(button);
    fireEvent.click(button);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(button).toHaveAttribute("aria-disabled", "true");
    const link = screen.getByRole("link", { name: "Next page" });
    const event = new MouseEvent("click", { bubbles: true, cancelable: true });
    fireEvent(link, event);
    expect(event.defaultPrevented).toBe(true);
    expect(screen.getByRole("status")).toHaveTextContent("Loading more");
    expect(container.querySelector('[aria-busy="true"]')).not.toBeNull();
    await act(async () => {
      resolve(articles([article.id, 10, 10]));
    });
    expect(container.querySelectorAll(".headline-row")).toHaveLength(2);
    expect(container.querySelector(".headline-row")).toBe(row);
    expect(button).toHaveFocus();
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByRole("status")).toHaveTextContent(
      "1 additional reports loaded. 2 displayed.",
    );
    expect(screen.getByText("2 displayed")).toBeInTheDocument();
    expect(fetch.mock.calls[0][1]).toMatchObject({
      cache: "no-store",
      credentials: "omit",
      redirect: "error",
    });
    expect(
      Object.fromEntries(new URL(String(fetch.mock.calls[0][0])).searchParams),
    ).toEqual({ category: "politics", cursor: "page2", limit: "20" });
  });
  it("keeps displayed reports after failure and retries the same cursor explicitly", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockRejectedValueOnce(new TypeError("offline"))
      .mockImplementationOnce(async () => articles([10]));
    vi.stubGlobal("fetch", fetch);
    render(<ProgressiveList {...props} />);
    await click();
    expect(screen.getByRole("status")).toHaveTextContent("could not be loaded");
    expect(screen.getByText(article.title)).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledTimes(1);
    await click();
    expect(screen.getByText("Report 10")).toBeInTheDocument();
    expect(
      fetch.mock.calls.map(([url]) =>
        new URL(String(url)).searchParams.get("cursor"),
      ),
    ).toEqual(["page2", "page2"]);
  });
  it("keeps expired traversal data and offers an explicit cursor-free restart only", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () =>
      json({ status: 400, code: "invalid_cursor" }, 400),
    );
    vi.stubGlobal("fetch", fetch);
    render(<ProgressiveList {...props} otherCursor="ranked-other" />);
    await click();
    expect(screen.getByText(article.title)).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Restart from the first page" }),
    ).toHaveAttribute(
      "href",
      "/categories/politics?stories_cursor=ranked-other",
    );
    expect(screen.queryByRole("link", { name: "Next page" })).toBeNull();
    await click();
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it("aborts/reset on filter navigation and ignores a late response after unmount", async () => {
    let resolve!: (value: Response) => void;
    const fetch = vi.fn<typeof globalThis.fetch>(
      () =>
        new Promise<Response>((done) => {
          resolve = done;
        }),
    );
    vi.stubGlobal("fetch", fetch);
    const { rerender } = render(<ProgressiveList {...props} />);
    await click();
    const next = { ...article, id: 100, title: "Sports seed" };
    rerender(
      <ProgressiveList
        {...props}
        scope={{ kind: "articles", query: { category: "sports" } }}
        base="/categories/sports"
        initial={{ kind: "articles", data: [next], meta: more("sports-next") }}
        now={now + 1000}
      />,
    );
    expect(fetch.mock.calls[0][1]?.signal?.aborted).toBe(true);
    await act(async () => {
      resolve(articles([10]));
    });
    expect(screen.queryByText("Report 10")).toBeNull();
    expect(screen.queryByText(article.title)).toBeNull();
    expect(screen.getByText("Sports seed")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Next page" })).toHaveAttribute(
      "href",
      "/categories/sports?cursor=sports-next",
    );
  });
  it("does not fetch or insert new first-page arrivals into the current traversal", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () =>
      articles([article.id, 10]),
    );
    vi.stubGlobal("fetch", fetch);
    const { rerender } = render(<ProgressiveList {...props} />);
    await click();
    expect(
      new URL(String(fetch.mock.calls[0][0])).searchParams.get("cursor"),
    ).toBe("page2");
    const arrival = { ...article, id: 99, title: "New arrival" };
    expect(screen.queryByText("New arrival")).toBeNull();
    rerender(
      <ProgressiveList
        {...props}
        initial={{
          kind: "articles",
          data: [arrival, article],
          meta: more("new-snapshot"),
        }}
        now={now + 5000}
      />,
    );
    expect(screen.getByText("New arrival")).toBeInTheDocument();
    expect(screen.queryByText("Report 10")).toBeNull();
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it("bounds retained pages without evicting focused content and retains ordinary continuation", async () => {
    let number = 9;
    const fetch = vi.fn<typeof globalThis.fetch>(async () =>
      articles([++number], "page" + (number - 7)),
    );
    vi.stubGlobal("fetch", fetch);
    const { container } = render(<ProgressiveList {...props} />);
    for (let index = 0; index < 4; index++) await click();
    const button = screen.getByRole("button", { name: "Load more" });
    button.focus();
    await click();
    expect(fetch).toHaveBeenCalledTimes(4);
    expect(container.querySelectorAll(".headline-row")).toHaveLength(5);
    expect(button).toHaveFocus();
    expect(screen.getByRole("status")).toHaveTextContent(
      "Reading limit reached",
    );
    expect(screen.getByRole("link", { name: "Next page" })).toHaveAttribute(
      "href",
      "/categories/politics?cursor=page6",
    );
  });
  it("never truncates a fetched page or evicts old rows to fit the item bound", async () => {
    const seed = Array.from({ length: 91 }, (_, index) => ({
      ...article,
      id: 100 + index,
      title: "Seed " + index,
    }));
    const fetch = vi.fn<typeof globalThis.fetch>(async () =>
      articles(
        Array.from({ length: 20 }, (_, index) => 1000 + index),
        "page3",
      ),
    );
    vi.stubGlobal("fetch", fetch);
    const { container } = render(
      <ProgressiveList
        {...props}
        initial={{ kind: "articles", data: seed, meta: more("page2") }}
      />,
    );
    await click();
    expect(container.querySelectorAll(".headline-row")).toHaveLength(91);
    expect(screen.queryByText("Report 1000")).toBeNull();
    expect(screen.getByRole("link", { name: "Next page" })).toHaveAttribute(
      "href",
      "/categories/politics?cursor=page2",
    );
    expect(screen.getByRole("status")).toHaveTextContent("reading limit");
  });
  it("rejects repeating continuation tokens before appending uncertain data", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () =>
      articles([10], "page2"),
    );
    vi.stubGlobal("fetch", fetch);
    render(<ProgressiveList {...props} />);
    await click();
    expect(screen.queryByText("Report 10")).toBeNull();
    expect(
      screen.getByRole("link", { name: "Restart from the first page" }),
    ).toBeInTheDocument();
    await click();
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it("retains API story order and uses stories_cursor for native ranked navigation", async () => {
    const second = {
      ...story,
      id: 2,
      score: 999,
      lead_article: {
        ...article,
        id: 20,
        story_id: 2,
        title: "Second ranked story",
      },
    };
    const fetch = vi.fn<typeof globalThis.fetch>(async () =>
      json({ data: [story, second], meta: more("ranked-page3") }),
    );
    vi.stubGlobal("fetch", fetch);
    render(
      <ProgressiveList
        {...props}
        scope={{ kind: "stories", query: { tag: "oyo" } }}
        initial={{ kind: "stories", data: [story], meta: more("ranked-page2") }}
        base="/tags/oyo"
        otherCursor="latest-page"
      />,
    );
    await click();
    expect(
      screen
        .getAllByRole("heading", { level: 3 })
        .map((item) => item.textContent),
    ).toEqual([
      expect.stringContaining(article.title),
      expect.stringContaining("Second ranked story"),
    ]);
    expect(new URL(String(fetch.mock.calls[0][0])).pathname).toBe(
      "/api/v1/stories",
    );
    expect(
      new URL(String(fetch.mock.calls[0][0])).searchParams.get("tag"),
    ).toBe("oyo");
    expect(screen.getByRole("link", { name: "Next page" })).toHaveAttribute(
      "href",
      "/tags/oyo?cursor=latest-page&stories_cursor=ranked-page3",
    );
  });
  it.each([429, 503])(
    "respects %s Retry-After without automatic page retries and cleans up reminders",
    async (status) => {
      const fetch = vi
        .fn<typeof globalThis.fetch>()
        .mockImplementationOnce(async () =>
          json(
            {
              status,
              code: status === 429 ? "rate_limited" : "service_unavailable",
            },
            status,
            { "retry-after": "5" },
          ),
        )
        .mockImplementationOnce(async () =>
          json({
            data: [{ ...article, id: 10, title: "Recovered result" }],
            meta: pageMeta,
          }),
        );
      vi.stubGlobal("fetch", fetch);
      const { unmount } = render(
        <ProgressiveList
          {...props}
          scope={{
            kind: "search",
            query: { q: "Oyo", category: "politics", publisher: "punch" },
          }}
          base="/search"
        />,
      );
      await click();
      expect(screen.getByRole("button", { name: "Load more" })).toHaveAttribute(
        "aria-disabled",
        "true",
      );
      await advance(4999);
      await click();
      expect(fetch).toHaveBeenCalledTimes(1);
      await advance(1);
      expect(fetch).toHaveBeenCalledTimes(1);
      await click();
      expect(screen.getByText("Recovered result")).toBeInTheDocument();
      expect(
        new URL(String(fetch.mock.calls[1][0])).searchParams.get("q"),
      ).toBe("Oyo");
      unmount();
      expect(vi.getTimerCount()).toBe(0);
    },
  );
  it("cleans a pending cooldown reminder on unmount", async () => {
    const timers = vi.spyOn(globalThis, "setTimeout");
    const clears = vi.spyOn(globalThis, "clearTimeout");
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        json({ status: 429, code: "rate_limited" }, 429, {
          "retry-after": "5",
        }),
      ),
    );
    const { unmount } = render(<ProgressiveList {...props} />);
    await click();
    const reminderIndex = timers.mock.calls.findLastIndex(
      ([, delay]) => delay === 5000,
    );
    expect(reminderIndex).toBeGreaterThanOrEqual(0);
    const reminder = timers.mock.results[reminderIndex].value;
    unmount();
    expect(clears).toHaveBeenCalledWith(reminder);
    await advance(6000);
    expect(globalThis.fetch).toHaveBeenCalledTimes(1);
  });
  it("shares a paginated-search backoff with publisher autocomplete", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () =>
      json({ status: 429, code: "rate_limited" }, 429, { "retry-after": "5" }),
    );
    vi.stubGlobal("fetch", fetch);
    render(
      <>
        <ProgressiveList
          {...props}
          scope={{ kind: "search", query: { q: "Oyo" } }}
          base="/search"
        />
        <PublisherPicker />
      </>,
    );
    await click();
    const input = screen.getByRole("combobox");
    input.focus();
    fireEvent.change(input, { target: { value: "Pu" } });
    await advance(4999);
    expect(fetch).toHaveBeenCalledTimes(1);
    await advance(1);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(
      screen.getByRole("button", { name: "Try suggestions again" }),
    ).toBeEnabled();
  });
});
