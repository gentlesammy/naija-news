// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest";
vi.mock("server-only", () => ({}));
import { getHealth, serverApi } from "./server";
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
describe("server-only API adapter", () => {
  it("uses its internal origin and preserves the existing health API", async () => {
    vi.stubEnv("API_INTERNAL_URL", "http://api:5000");
    const body = {
      data: {
        status: "ok",
        service: "news",
        version: "1",
        time: "2026-11-14T12:00:00Z",
      },
      meta: {},
    };
    const fetchMock = vi.fn<typeof fetch>(
      async () =>
        new Response(JSON.stringify(body), {
          headers: { "content-type": "application/json" },
        }),
    );
    vi.stubGlobal("fetch", fetchMock);
    expect(await getHealth()).toEqual(body);
    expect(fetchMock.mock.calls[0][0]).toBe("http://api:5000/api/v1/health");
  });
  it("rejects an invalid server origin before sending a request", () => {
    vi.stubEnv("API_INTERNAL_URL", "https://user:secret@api/");
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    expect(() => serverApi()).toThrow();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
