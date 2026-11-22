import { describe, expect, it, vi } from "vitest";
import { createAdminApiClient } from "./client";

const csrf = "C".repeat(43);
const rotated = "R".repeat(43);
const login = { email: "viewer@example.test", password: "fixture password" };
const ok = (data: unknown, meta = {}) => Response.json({ data, meta });

describe("typed admin transport", () => {
  it("uses one credentialed same-origin request with the latest memory-only proof", async () => {
    const transport = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(ok({ csrf_token: csrf }))
      .mockResolvedValueOnce(ok({ csrf_token: rotated, state: "password" }))
      .mockResolvedValueOnce(ok({}));
    const client = createAdminApiClient({ fetch: transport });
    await expect(
      client.request("login", { body: login }),
    ).rejects.toMatchObject({ kind: "input" });
    expect(transport).not.toHaveBeenCalled();
    await client.csrf();
    await client.request("login", { body: login });
    await client.request("logout", { body: {} });
    expect(transport.mock.calls.map(([url]) => url)).toEqual([
      "/api/v1/admin/auth/csrf",
      "/api/v1/admin/auth/login",
      "/api/v1/admin/auth/logout",
    ]);
    expect(transport.mock.calls[0][1]).toMatchObject({
      credentials: "same-origin",
      mode: "same-origin",
      cache: "no-store",
      redirect: "error",
      referrer: "",
      referrerPolicy: "no-referrer",
    });
    expect(transport.mock.calls[1][1]).toMatchObject({
      method: "POST",
      body: JSON.stringify(login),
      referrer: "",
      referrerPolicy: "origin",
      headers: { "X-CSRF-Token": csrf, "Content-Type": "application/json" },
    });
    expect(transport.mock.calls[2][1]?.headers).toMatchObject({
      "X-CSRF-Token": rotated,
    });
    await expect(
      client.request("login", { body: login }),
    ).rejects.toMatchObject({ kind: "input" });
    await expect(
      createAdminApiClient({ fetch: transport }).request("login", {
        body: login,
      }),
    ).rejects.toMatchObject({ kind: "input" });
    expect(transport).toHaveBeenCalledTimes(3);
  });

  it("limits paths and query values before crossing the fetch boundary", async () => {
    const transport = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(ok([], { next_cursor: null }));
    const client = createAdminApiClient({ fetch: transport });
    await expect(
      client.request("accept", {
        path: { token: "../auth/csrf" },
        body: { password: login.password },
      }),
    ).rejects.toMatchObject({ kind: "input" });
    await expect(
      client.request("userSessions", { path: { user_id: -1 } }),
    ).rejects.toMatchObject({ kind: "input" });
    await expect(
      client.request("users", { query: { limit: 101 } }),
    ).rejects.toMatchObject({ kind: "input" });
    await client.request("users", {
      query: { limit: 20, cursor: "+opaque/=" },
    });
    expect(transport.mock.calls[0][0]).toBe(
      "/api/v1/admin/users?limit=20&cursor=%2Bopaque%2F%3D",
    );
    expect(transport).toHaveBeenCalledTimes(1);
  });

  it("rejects invalid response fields and never retries a failed mutation", async () => {
    const transport = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(ok({ csrf_token: csrf, debug: "extra" }))
      .mockResolvedValueOnce(ok({ csrf_token: csrf }))
      .mockResolvedValueOnce(
        new Response("service unavailable", {
          status: 503,
          headers: { "Retry-After": "11" },
        }),
      );
    const client = createAdminApiClient({ fetch: transport });
    await expect(client.csrf()).rejects.toMatchObject({ kind: "contract" });
    await client.csrf();
    await expect(
      client.request("login", { body: login }),
    ).rejects.toMatchObject({
      status: 503,
      retryAfterSeconds: 11,
    });
    expect(transport).toHaveBeenCalledTimes(3);
  });

  it("discards an in-flight CSRF result after clearing the client", async () => {
    let respond!: (response: Response) => void;
    const transport = vi.fn<typeof fetch>().mockImplementation(
      () =>
        new Promise<Response>((resolve) => {
          respond = resolve;
        }),
    );
    const client = createAdminApiClient({ fetch: transport });
    const pending = client.csrf();
    await vi.waitFor(() => expect(transport).toHaveBeenCalledTimes(1));
    client.clear();
    respond(ok({ csrf_token: csrf }));
    await expect(pending).rejects.toMatchObject({ kind: "aborted" });
    await expect(
      client.request("login", { body: login }),
    ).rejects.toMatchObject({ kind: "input" });
  });
});
