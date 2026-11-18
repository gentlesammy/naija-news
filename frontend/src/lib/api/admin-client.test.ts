import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, createAdminApiClient, createApiClient } from "./client";

afterEach(() => vi.unstubAllGlobals());

describe("isolated admin transport", () => {
  it("uses a fixed same-origin path, includes cookies and never uses the public origin", async () => {
    const response = { data: { csrf_token: "a".repeat(43) }, meta: {} };
    const transport = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(response), {
        headers: { "Content-Type": "application/json" },
      }),
    );
    expect(await createAdminApiClient({ fetch: transport }).csrf()).toEqual(
      response,
    );
    expect(transport).toHaveBeenCalledWith(
      "/api/v1/admin/auth/csrf",
      expect.objectContaining({
        method: "GET",
        credentials: "same-origin",
        cache: "no-store",
        redirect: "error",
      }),
    );
    const options = transport.mock.calls[0][1];
    expect(options.headers).not.toHaveProperty("Authorization");
    expect(options.headers).not.toHaveProperty("Cookie");
  });

  it("validates admin responses using generated rules", async () => {
    const transport = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ data: { csrf_token: "short" }, meta: {} }),
        {
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    await expect(
      createAdminApiClient({ fetch: transport }).csrf(),
    ).rejects.toMatchObject({ kind: "contract" });
    expect(transport).toHaveBeenCalledTimes(1);
  });

  it("keeps errors generic and never retries bootstrap automatically", async () => {
    const transport = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ status: 503, code: "service_unavailable" }),
        {
          status: 503,
          headers: {
            "Content-Type": "application/problem+json",
            "Retry-After": "5",
          },
        },
      ),
    );
    await expect(
      createAdminApiClient({ fetch: transport }).csrf(),
    ).rejects.toMatchObject({
      kind: "problem",
      status: 503,
      retryAfterSeconds: 5,
    });
    expect(transport).toHaveBeenCalledTimes(1);
  });

  it("preserves public cookie omission and public response semantics", async () => {
    const transport = vi
      .fn()
      .mockRejectedValue(new Error("private network details"));
    await expect(
      createApiClient({ fetch: transport }).request("health", {}),
    ).rejects.toBeInstanceOf(ApiError);
    expect(transport.mock.calls[0][1].credentials).toBe("omit");
    expect(transport.mock.calls[0][1].cache).toBe("no-store");
  });
});
