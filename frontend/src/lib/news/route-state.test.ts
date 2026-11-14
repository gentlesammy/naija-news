import { afterEach, describe, expect, it, vi } from "vitest";
import { newsMetadata, pageQuery, storyId, validSlug } from "./route-state";
afterEach(() => vi.unstubAllEnvs());
describe("public route state and metadata", () => {
  it.each([
    { cursor: ["a", "b"] },
    { cursor: "" },
    { cursor: "a b" },
    { cursor: "a\n" },
    { cursor: "a".repeat(4097) },
    { q: "unused" },
    { limit: "100" },
  ])("rejects repeated, unsupported and malformed query state %j", (query) => {
    expect(pageQuery(query)).toEqual({ ok: false });
  });
  it("preserves opaque cursor punctuation without forwarding extra filters", () => {
    expect(pageQuery({ cursor: "opaque+/=.&token" })).toEqual({
      ok: true,
      cursor: "opaque+/=.&token",
    });
    expect(pageQuery({})).toEqual({ ok: true, cursor: undefined });
  });
  it("validates slugs and canonical safe positive IDs", () => {
    expect(validSlug("politics")).toBe(true);
    for (const value of [
      "Politics",
      "../politics",
      "politics\n",
      "a".repeat(101),
    ])
      expect(validSlug(value)).toBe(false);
    expect(storyId("5")).toBe(5);
    for (const value of ["0", "01", "5\n", "-1", "1.5", "9007199254740992"])
      expect(storyId(value)).toBeNull();
  });
  it("uses only the configured origin and omits cursors from canonical resource URLs", () => {
    vi.stubEnv("SITE_URL", "https://news.example");
    expect(
      newsMetadata("Politics news", "Latest headlines", "/categories/politics"),
    ).toMatchObject({
      title: "Politics news | NaijaNews",
      alternates: { canonical: "https://news.example/categories/politics" },
      robots: { index: true },
    });
    expect(newsMetadata("Unavailable", "Try again", "/", false)).toMatchObject({
      alternates: { canonical: undefined },
      robots: { index: false },
    });
  });
  it("omits the canonical if SITE_URL is not configured and rejects unsafe configuration", () => {
    vi.stubEnv("SITE_URL", "");
    expect(newsMetadata("News", "Latest", "/").alternates).toEqual({
      canonical: undefined,
    });
    vi.stubEnv("SITE_URL", "https://user:secret@news.example");
    expect(() => newsMetadata("News", "Latest", "/")).toThrow("SITE_URL");
  });
});
