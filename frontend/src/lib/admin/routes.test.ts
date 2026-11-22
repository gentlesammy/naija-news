import { describe, expect, it, vi } from "vitest";
import { safeReturn, signInPath, takeInviteFragment } from "./routes";

describe("admin entry routes", () => {
  it("preserves only known admin return destinations", () => {
    expect(safeReturn("/admin/sessions")).toBe("sessions");
    expect(signInPath("users")).toBe("/admin/login?next=%2Fadmin%2Fusers");
    for (const destination of [
      "//outside.test/admin/users",
      "/admin/users?redirect=/",
      "/admin/users#return",
      "/admin%2Fusers",
      ["/admin/users", "/admin/invites"],
    ])
      expect(safeReturn(destination)).toBe("account");
  });

  it("removes valid and invalid fragments without retaining an input query", () => {
    const replaceState = vi.fn();
    const history = { state: null, replaceState };
    const location = { pathname: "/admin/invite", search: "?unknown=proof" };
    const token = "I".repeat(43);
    expect(
      takeInviteFragment(
        { ...location, hash: `#token=${token}` } as Location,
        history as unknown as History,
      ),
    ).toBe(token);
    expect(
      takeInviteFragment(
        { ...location, hash: `#token=${token}&extra=1` } as Location,
        history as unknown as History,
      ),
    ).toBe("");
    expect(replaceState.mock.calls).toEqual([
      [null, "", "/admin/invite"],
      [null, "", "/admin/invite"],
    ]);
  });
});
