import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PublisherPicker } from "./publisher-picker";
import { publisher } from "@/lib/api/fixtures.test-support";
let epoch = Date.UTC(2030, 0, 1);
const response = (data = [publisher]) =>
  new Response(
    JSON.stringify({ data, meta: { has_more: false, next_cursor: null } }),
    { headers: { "content-type": "application/json" } },
  );
const problem = (status: number) =>
  new Response(
    JSON.stringify({
      status,
      code: status === 429 ? "rate_limited" : "service_unavailable",
    }),
    {
      status,
      headers: {
        "content-type": "application/problem+json",
        "retry-after": "5",
      },
    },
  );
beforeEach(() => {
  epoch += 86400000;
  vi.useFakeTimers();
  vi.setSystemTime(epoch);
  vi.stubEnv("NEXT_PUBLIC_API_URL", "http://public.fixture");
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});
const advance = (ms: number) =>
  act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
function input() {
  const element = screen.getByRole("combobox");
  element.focus();
  return element;
}
describe("publisher autocomplete enhancement", () => {
  it("debounces literal prefixes and selects canonical slugs with keyboard focus retained", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () => response());
    vi.stubGlobal("fetch", fetch);
    render(<PublisherPicker />);
    const field = input();
    fireEvent.change(field, { target: { value: "P" } });
    await advance(500);
    expect(fetch).not.toHaveBeenCalled();
    fireEvent.change(field, { target: { value: "Pu" } });
    await advance(200);
    fireEvent.change(field, { target: { value: "%_\\" } });
    await advance(399);
    expect(fetch).not.toHaveBeenCalled();
    await advance(1);
    expect(new URL(String(fetch.mock.calls[0][0])).searchParams.get("q")).toBe(
      "%_\\",
    );
    expect(fetch.mock.calls[0][1]).toMatchObject({
      cache: "no-store",
      credentials: "omit",
      redirect: "error",
    });
    fireEvent.keyDown(field, { key: "ArrowDown" });
    expect(field).toHaveAttribute(
      "aria-activedescendant",
      screen.getByRole("option").id,
    );
    fireEvent.keyDown(field, { key: "Enter" });
    expect(screen.getByLabelText("Publisher (optional)")).toHaveValue("punch");
    expect(field).toHaveFocus();
    expect(screen.queryByRole("listbox")).toBeNull();
    await advance(3000);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it("wraps keyboard selection upward and closes the option list with Escape", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        response([
          publisher,
          { ...publisher, id: 2, slug: "vanguard", name: "Vanguard" },
        ]),
      ),
    );
    render(<PublisherPicker />);
    const field = input();
    fireEvent.change(field, { target: { value: "news" } });
    await advance(400);
    fireEvent.keyDown(field, { key: "ArrowUp" });
    expect(field).toHaveAttribute(
      "aria-activedescendant",
      screen.getByRole("option", { name: "Vanguard" }).id,
    );
    fireEvent.keyDown(field, { key: "Escape" });
    expect(field).not.toHaveAttribute("aria-activedescendant");
    expect(field).toHaveAttribute("aria-expanded", "false");
    expect(field).toHaveFocus();
  });
  it("accepts Unicode prefixes literally and never adds article search operators", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () => response());
    vi.stubGlobal("fetch", fetch);
    render(<PublisherPicker />);
    const field = input();
    const q = "\u1ecc\u0300y\u1ecd\u0301";
    fireEvent.change(field, { target: { value: q } });
    await advance(400);
    expect(new URL(String(fetch.mock.calls[0][0])).searchParams.get("q")).toBe(
      q,
    );
  });
  it("ignores late obsolete responses even if a transport ignores abort", async () => {
    let first!: (value: Response) => void;
    const pending = new Promise<Response>((resolve) => {
      first = resolve;
    });
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementationOnce(() => pending)
      .mockImplementationOnce(async () =>
        response([{ ...publisher, id: 2, slug: "vanguard", name: "Vanguard" }]),
      );
    vi.stubGlobal("fetch", fetch);
    render(<PublisherPicker />);
    const field = input();
    fireEvent.change(field, { target: { value: "Pu" } });
    await advance(400);
    fireEvent.change(field, { target: { value: "Va" } });
    expect(fetch.mock.calls[0][1]?.signal?.aborted).toBe(true);
    await advance(2000);
    expect(screen.getByRole("option")).toHaveTextContent("Vanguard");
    await act(async () => {
      first(response());
    });
    expect(screen.getByRole("option")).toHaveTextContent("Vanguard");
  });
  it("cancels queued work on Escape/blur and active requests on unmount", async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(
      () => new Promise(() => undefined),
    );
    vi.stubGlobal("fetch", fetch);
    const { unmount } = render(<PublisherPicker />);
    const field = input();
    fireEvent.change(field, { target: { value: "Pu" } });
    fireEvent.keyDown(field, { key: "Escape" });
    await advance(1000);
    expect(fetch).not.toHaveBeenCalled();
    fireEvent.change(field, { target: { value: "Va" } });
    act(() => field.blur());
    expect(screen.getByRole("status")).toHaveTextContent("Suggestions closed");
    await advance(1000);
    expect(fetch).not.toHaveBeenCalled();
    field.focus();
    fireEvent.change(field, { target: { value: "Punch" } });
    await advance(400);
    unmount();
    expect(fetch.mock.calls[0][1]?.signal?.aborted).toBe(true);
  });
  it("supports pointer selection without blurring and leaves native filter editing usable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => response()),
    );
    render(<PublisherPicker initialPublisher="vanguard" />);
    const field = input();
    fireEvent.change(field, { target: { value: "Pu" } });
    await advance(400);
    const option = screen.getByRole("option");
    fireEvent.mouseDown(option);
    fireEvent.click(option);
    expect(field).toHaveFocus();
    expect(screen.getByLabelText("Publisher (optional)")).toHaveValue("punch");
    fireEvent.change(screen.getByLabelText("Publisher (optional)"), {
      target: { value: "" },
    });
    expect(screen.getByLabelText("Publisher (optional)")).toHaveValue("");
  });
  it.each([429, 503])(
    "respects %s Retry-After across edited queries and retries only by user action",
    async (status) => {
      const fetch = vi
        .fn<typeof globalThis.fetch>()
        .mockImplementationOnce(async () => problem(status))
        .mockImplementationOnce(async () => response());
      vi.stubGlobal("fetch", fetch);
      render(<PublisherPicker />);
      const field = input();
      fireEvent.change(field, { target: { value: "Pu" } });
      await advance(400);
      expect(
        screen.getByRole("button", { name: "Try suggestions again" }),
      ).toBeDisabled();
      fireEvent.change(field, { target: { value: "Punch" } });
      await advance(4999);
      expect(fetch).toHaveBeenCalledTimes(1);
      await advance(1);
      expect(
        screen.getByRole("button", { name: "Try suggestions again" }),
      ).toBeEnabled();
      expect(fetch).toHaveBeenCalledTimes(1);
      fireEvent.click(
        screen.getByRole("button", { name: "Try suggestions again" }),
      );
      await advance(400);
      expect(fetch).toHaveBeenCalledTimes(2);
      expect(screen.getByRole("option")).toHaveTextContent("Punch");
    },
  );
  it("carries a server search cooldown into autocomplete without issuing a request on mount", async () => {
    const fetch = vi.fn(async () => response());
    vi.stubGlobal("fetch", fetch);
    render(<PublisherPicker retryAfterSeconds={5} />);
    const field = input();
    fireEvent.change(field, { target: { value: "Pu" } });
    await advance(5000);
    expect(fetch).not.toHaveBeenCalled();
    expect(
      screen.getByRole("button", { name: "Try suggestions again" }),
    ).toBeEnabled();
  });
  it("shows empty and network failure states while preserving manual publisher input", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockImplementationOnce(async () => response([]))
      .mockRejectedValueOnce(new TypeError("offline"));
    vi.stubGlobal("fetch", fetch);
    render(<PublisherPicker />);
    const field = input();
    fireEvent.change(field, { target: { value: "ZZ" } });
    await advance(400);
    expect(screen.getByRole("status")).toHaveTextContent(
      "No matching publishers",
    );
    fireEvent.change(field, { target: { value: "Pu" } });
    await advance(2000);
    expect(screen.getByRole("status")).toHaveTextContent("unavailable");
    expect(screen.getByLabelText("Publisher (optional)")).toBeEnabled();
  });
});
