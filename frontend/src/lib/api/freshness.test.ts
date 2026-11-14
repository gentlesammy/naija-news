import { describe, expect, it } from "vitest";
import { responseFreshness } from "./freshness";
const startedAt = Date.parse("2026-11-14T12:00:00Z");
function headers(values = {}) {
  return new Headers({
    "cache-control": "public, max-age=60, must-revalidate",
    age: "10",
    date: "Sat, 14 Nov 2026 12:00:00 GMT",
    expires: "Sat, 14 Nov 2026 12:00:50 GMT",
    ...values,
  });
}
describe("original response deadlines", () => {
  it("subtracts Age, network duration and skew; never restarts a full TTL", () => {
    const result = responseFreshness(headers(), startedAt, startedAt + 2000);
    expect(result.expiresAt).toBe(startedAt + 47000);
    expect(result.expiresAt! - result.receivedAt).toBeLessThan(60000);
  });
  it("uses the earliest Date/Expires bound and shorter story lifetime", () => {
    expect(
      responseFreshness(
        headers({ expires: "Sat, 14 Nov 2026 12:00:04 GMT" }),
        startedAt,
        startedAt + 1000,
      ).expiresAt,
    ).toBe(startedAt + 2000);
    expect(
      responseFreshness(headers({ age: "0" }), startedAt, startedAt + 1000, 5)
        .expiresAt,
    ).toBe(startedAt + 3000);
  });
  it.each([
    { "cache-control": "private, max-age=60" },
    { "cache-control": "public, no-store, max-age=60" },
    { "cache-control": "public, max-age=60, max-age=30" },
    { age: "" },
    { age: "-1" },
    { age: "60" },
    { date: "invalid" },
    { expires: "invalid" },
    { date: "Sat, 14 Nov 2026 12:01:00 GMT" },
    { expires: "Sat, 14 Nov 2026 11:59:00 GMT" },
  ])("refuses uncertain/stale headers %j", (values) => {
    expect(
      responseFreshness(headers(values), startedAt, startedAt + 1000).expiresAt,
    ).toBeNull();
  });
  it("does not make an old or backwards-clock response fresh", () => {
    expect(
      responseFreshness(headers(), startedAt, startedAt + 61000).expiresAt,
    ).toBeNull();
    expect(
      responseFreshness(headers(), startedAt, startedAt - 1).expiresAt,
    ).toBeNull();
  });
});
