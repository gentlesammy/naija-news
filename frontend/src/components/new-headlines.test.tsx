import { act, fireEvent, render, screen } from "@testing-library/react";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NewHeadlines } from "./new-headlines";
import { blockReadRequests } from "@/lib/api/query-gate";

let epoch = Date.UTC(2040, 0, 1);
beforeEach(() => {
  epoch += 86400000;
  vi.useFakeTimers();
  vi.setSystemTime(epoch);
  vi.spyOn(Math, "random").mockReturnValue(0);
  vi.spyOn(document, "visibilityState", "get").mockReturnValue("visible");
  vi.stubEnv("NEXT_PUBLIC_API_URL", "http://public.fixture");
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
const advance = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
const json = (count: number, version = "next-version") =>
  new Response(
    JSON.stringify({ data: { new_count: count, version }, meta: {} }),
    { headers: { "content-type": "application/json" } },
  );
const problem = (status: number, code: string, retry = "5") =>
  new Response(JSON.stringify({ status, code, title: "Fixture" }), {
    status,
    headers: {
      "content-type": "application/problem+json",
      "retry-after": retry,
    },
  });
const props = { baseline: "rendered-baseline", base: "/categories/politics" };
const visible = async (state: DocumentVisibilityState) => {
  vi.spyOn(document, "visibilityState", "get").mockReturnValue(state);
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
};
const since = (
  fetch: ReturnType<typeof vi.fn<typeof globalThis.fetch>>,
  index: number,
) => new URL(String(fetch.mock.calls[index][0])).searchParams.get("since");

describe("global new-headlines enhancement", () => {
  it("server-renders ordinary refresh navigation without inactive polling controls", () => {
    const html = renderToStaticMarkup(<NewHeadlines {...props} />);
    expect(html).toContain('href="/categories/politics"');
    expect(html).toContain("Refresh headlines");
    expect(html).not.toContain("<button");
    expect(html).not.toContain("new headlines across");
  });
  it("announces counts within 60 seconds without advancing the displayed baseline or moving focus", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(json(2, "version-two"))
      .mockResolvedValueOnce(json(5, "version-five"));
    vi.stubGlobal("fetch", fetch);
    const { container } = render(<NewHeadlines {...props} />);
    const link = screen.getByRole("link", { name: "Refresh headlines" });
    link.focus();
    await advance(44999);
    expect(fetch).not.toHaveBeenCalled();
    await advance(1);
    expect(
      screen.getByText("2 new headlines across all categories"),
    ).toBeInTheDocument();
    expect(container.querySelector('[aria-live="polite"]')).toHaveAttribute(
      "aria-atomic",
      "true",
    );
    expect(link).toHaveFocus();
    await advance(45000);
    expect(
      screen.getByText("5 new headlines across all categories"),
    ).toBeInTheDocument();
    expect([since(fetch, 0), since(fetch, 1)]).toEqual([
      props.baseline,
      props.baseline,
    ]);
    for (const [url, options] of fetch.mock.calls) {
      expect(new URL(String(url)).searchParams.size).toBe(1);
      expect(options).toMatchObject({ cache: "no-store", credentials: "omit" });
    }
  });
  it("uses only an explicit initial baseline when no article version is supplied", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(json(0, "initial-baseline"))
      .mockResolvedValueOnce(json(1));
    vi.stubGlobal("fetch", fetch);
    render(<NewHeadlines base="/" />);
    await advance(45000);
    await advance(45000);
    expect([since(fetch, 0), since(fetch, 1)]).toEqual([
      "initial",
      "initial-baseline",
    ]);
    expect(
      screen.getByText("1 new headline across all categories"),
    ).toBeInTheDocument();
  });
  it("stays idle while initially hidden and resumes once without catch-up storms", async () => {
    vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    const fetch = vi.fn<typeof globalThis.fetch>(async () => json(3));
    vi.stubGlobal("fetch", fetch);
    render(<NewHeadlines {...props} />);
    await advance(3600000);
    expect(fetch).not.toHaveBeenCalled();
    await visible("visible");
    await advance(0);
    expect(fetch).toHaveBeenCalledOnce();
    await advance(44999);
    expect(fetch).toHaveBeenCalledOnce();
    await advance(1);
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it("aborts hidden in-flight work and rejects its late count", async () => {
    let resolve!: (value: Response) => void;
    const fetch = vi.fn<typeof globalThis.fetch>(
      () =>
        new Promise((done) => {
          resolve = done;
        }),
    );
    vi.stubGlobal("fetch", fetch);
    render(<NewHeadlines {...props} />);
    await advance(45000);
    const signal = fetch.mock.calls[0][1]!.signal!;
    await visible("hidden");
    expect(signal.aborted).toBe(true);
    await act(async () => {
      resolve(json(99));
    });
    expect(screen.queryByText(/99 new/)).toBeNull();
    await visible("visible");
    await advance(44999);
    expect(fetch).toHaveBeenCalledOnce();
  });
  it("never overlaps slow polls and releases owned timers/listeners on unmount", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(
      () => new Promise(() => undefined),
    );
    vi.stubGlobal("fetch", fetch);
    const remove = vi.spyOn(document, "removeEventListener");
    const { unmount } = render(<NewHeadlines {...props} />);
    await advance(45000);
    await advance(4000);
    expect(fetch).toHaveBeenCalledOnce();
    const signal = fetch.mock.calls[0][1]!.signal!;
    unmount();
    expect(signal.aborted).toBe(true);
    expect(remove).toHaveBeenCalledWith(
      "visibilitychange",
      expect.any(Function),
    );
    await advance(3600000);
    expect(fetch).toHaveBeenCalledOnce();
  });
  it.each([429, 503])(
    "honours %i Retry-After, exponential backoff and visibility changes",
    async (status) => {
      const fetch = vi
        .fn<typeof globalThis.fetch>()
        .mockResolvedValueOnce(problem(status, "service_unavailable", "120"))
        .mockResolvedValueOnce(json(4));
      vi.stubGlobal("fetch", fetch);
      render(<NewHeadlines {...props} />);
      await advance(45000);
      expect(screen.getByText(/Update checks are delayed/)).toBeInTheDocument();
      await visible("hidden");
      await advance(30000);
      await visible("visible");
      await advance(89999);
      expect(fetch).toHaveBeenCalledOnce();
      await advance(1);
      expect(fetch).toHaveBeenCalledTimes(2);
      expect(since(fetch, 1)).toBe(props.baseline);
    },
  );
  it("honours another public reader's shared cooldown before starting", async () => {
    blockReadRequests(120);
    const fetch = vi.fn<typeof globalThis.fetch>(async () => json(1));
    vi.stubGlobal("fetch", fetch);
    render(<NewHeadlines {...props} />);
    await advance(119999);
    expect(fetch).not.toHaveBeenCalled();
    await advance(1);
    expect(fetch).toHaveBeenCalledOnce();
  });
  it("backs off transport errors and retains the last known count and baseline", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(json(2))
      .mockRejectedValueOnce(new TypeError("Network down"))
      .mockResolvedValueOnce(json(4));
    vi.stubGlobal("fetch", fetch);
    render(<NewHeadlines {...props} />);
    await advance(45000);
    await advance(45000);
    expect(
      screen.getByText("2 new headlines across all categories"),
    ).toBeInTheDocument();
    await advance(89999);
    expect(fetch).toHaveBeenCalledTimes(2);
    await advance(1);
    expect(fetch).toHaveBeenCalledTimes(3);
    expect(since(fetch, 2)).toBe(props.baseline);
  });
  it("requires explicit expired-version recovery and never adopts a new baseline over old rows", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(problem(400, "invalid_update_version"))
      .mockResolvedValueOnce(json(0, "recovered"));
    vi.stubGlobal("fetch", fetch);
    render(<NewHeadlines {...props} />);
    await advance(45000);
    await advance(3600000);
    expect(fetch).toHaveBeenCalledOnce();
    const button = screen.getByRole("button", {
      name: "Restart update checks",
    });
    button.focus();
    await act(async () => {
      fireEvent.click(button);
    });
    expect(since(fetch, 1)).toBe("initial");
    expect(
      screen.getByText(
        /Refresh headlines to replace this feed and its baseline/,
      ),
    ).toBeInTheDocument();
    expect(button).toHaveFocus();
    expect(button).toHaveAttribute("aria-disabled", "true");
    await advance(3600000);
    expect(fetch).toHaveBeenCalledTimes(2);
  });
  it("requires explicit retry after recovery fails and respects its cooldown", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockResolvedValueOnce(problem(400, "invalid_update_version"))
      .mockResolvedValueOnce(problem(503, "service_unavailable", "120"))
      .mockResolvedValueOnce(json(0));
    vi.stubGlobal("fetch", fetch);
    render(<NewHeadlines {...props} />);
    await advance(45000);
    const button = screen.getByRole("button", {
      name: "Restart update checks",
    });
    await act(async () => {
      fireEvent.click(button);
    });
    fireEvent.click(button);
    expect(fetch).toHaveBeenCalledTimes(2);
    await visible("hidden");
    await advance(120000);
    await visible("visible");
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(button).toHaveAttribute("aria-disabled", "false");
    await act(async () => {
      fireEvent.click(button);
    });
    expect(fetch).toHaveBeenCalledTimes(3);
  });
  it("does not stop the current feed when refresh is opened in another tab", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () => json(1));
    vi.stubGlobal("fetch", fetch);
    render(<NewHeadlines {...props} />);
    const link = screen.getByRole("link", { name: "Refresh headlines" });
    link.addEventListener("click", (event) => event.preventDefault());
    fireEvent.click(link, { ctrlKey: true });
    await advance(45000);
    expect(fetch).toHaveBeenCalledOnce();
    expect(screen.queryByText("Refreshing headlines.")).toBeNull();
  });
  it("resets counts and cancels pending polls when a new server feed/baseline arrives", async () => {
    let resolve!: (value: Response) => void;
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementationOnce(
        () =>
          new Promise((done) => {
            resolve = done;
          }),
      )
      .mockResolvedValueOnce(json(1));
    vi.stubGlobal("fetch", fetch);
    const { rerender } = render(<NewHeadlines {...props} />);
    await advance(45000);
    const signal = fetch.mock.calls[0][1]!.signal!;
    rerender(<NewHeadlines baseline="fresh-feed" base="/tags/oyo" />);
    expect(signal.aborted).toBe(true);
    await act(async () => {
      resolve(json(90));
    });
    expect(screen.queryByText(/90 new/)).toBeNull();
    await advance(45000);
    expect(since(fetch, 1)).toBe("fresh-feed");
    expect(
      screen.getByRole("link", { name: "Refresh headlines" }),
    ).toHaveAttribute("href", "/tags/oyo");
  });
  it("cancels polls on refresh navigation and removes cursor state from the destination", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () => json(3));
    vi.stubGlobal("fetch", fetch);
    render(<NewHeadlines {...props} />);
    await advance(45000);
    const link = screen.getByRole("link", { name: "Refresh headlines" });
    // Prevent jsdom document navigation; component itself uses the native link.
    link.addEventListener("click", (event) => event.preventDefault());
    fireEvent.click(link);
    expect(link).toHaveAttribute("href", "/categories/politics");
    await advance(3600000);
    expect(fetch).toHaveBeenCalledOnce();
    expect(screen.getByText("Refreshing headlines.")).toBeInTheDocument();
  });
  it("bounds healthy jitter to two seconds", async () => {
    vi.spyOn(Math, "random").mockReturnValue(0.999999);
    const fetch = vi.fn<typeof globalThis.fetch>(async () => json(1));
    vi.stubGlobal("fetch", fetch);
    render(<NewHeadlines {...props} />);
    await advance(46999);
    expect(fetch).not.toHaveBeenCalled();
    await advance(1);
    expect(fetch).toHaveBeenCalledOnce();
  });
  it.each([-1, 1.5, Number.MAX_SAFE_INTEGER + 1])(
    "fails closed on unsafe poll count %s",
    async (count) => {
      const fetch = vi.fn<typeof globalThis.fetch>(async () => json(count));
      vi.stubGlobal("fetch", fetch);
      render(<NewHeadlines {...props} />);
      await advance(45000);
      expect(
        screen.getByRole("button", { name: "Restart update checks" }),
      ).toBeInTheDocument();
      await advance(450000);
      expect(fetch).toHaveBeenCalledOnce();
    },
  );
});
