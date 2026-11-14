import { describe, expect, it } from "vitest";
import { publicationTime } from "./publication-time";
const published = "2026-11-14T23:30:00Z";
const timestamp = Date.parse(published);
describe("publication time", () => {
  it.each([
    [0, "Just now"],
    [59, "Just now"],
    [60, "1 minute ago"],
    [3600, "1 hour ago"],
    [86400, "yesterday"],
  ])("handles %i seconds elapsed", (elapsed, expected) => {
    expect(
      publicationTime(published, timestamp + Number(elapsed) * 1000)?.relative,
    ).toBe(expected);
  });
  it("shows WAT across the UTC day boundary without changing the UTC datetime", () => {
    expect(publicationTime(published, timestamp)).toMatchObject({
      dateTime: published.replace("Z", ".000Z"),
      absolute: "15 Nov 2026, 00:30 WAT",
    });
  });
  it("handles future clocks and invalid input explicitly", () => {
    expect(publicationTime(published, timestamp - 30000)?.relative).toBe(
      "Just now",
    );
    expect(publicationTime(published, timestamp - 120000)?.relative).toBe(
      "Scheduled publication",
    );
    expect(publicationTime("invalid", timestamp)).toBeNull();
    expect(publicationTime(published, NaN)).toBeNull();
  });
});
