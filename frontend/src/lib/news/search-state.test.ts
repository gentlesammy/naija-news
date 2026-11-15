import { describe, expect, it } from "vitest";
import { searchQuery, searchHref, validQueryText } from "./search-state";
describe("search URL and text boundaries", () => {
  it("distinguishes the initial form from empty, invalid and repeated requests", () => {
    expect(searchQuery({})).toMatchObject({ idle: true, values: { q: "" } });
    for (const params of [
      { q: "" },
      { q: "a" },
      { q: ["one", "two"] },
      { q: "news", tag: "oyo" },
      { q: "news", limit: "99" },
      { cursor: "next" },
      { q: "news", publisher: "bad slug" },
      { q: "news", category: ["one", "two"] },
    ])
      expect(searchQuery(params).issue).toBeTruthy();
    expect(
      searchQuery({ q: "news", category: "", publisher: "" }).values,
    ).toEqual({ q: "news" });
  });
  it.each([
    "Oyo",
    "\u1ecc\u0300y\u1ecd\u0301",
    '"fuel subsidy" -petrol',
    "Tinubu OR subsidy",
    "%_\\",
    "-negative-only",
    "!!",
    "\tnews\r\n",
    "\ufeffa",
    "\u1100\u1161\u11a8".repeat(200),
    "\ud83d\ude00".repeat(200),
  ])("validates text bounds without interpreting or rewriting %j", (q) => {
    expect(validQueryText(q)).toBe(true);
    expect(searchQuery({ q }).values.q).toBe(q);
  });
  it.each([
    "a",
    "\u00e9",
    "e\u0301",
    "a".repeat(201),
    "\ud800x",
    "news\u0000",
    "\u001cnews",
    "news\u0085",
    "  ",
    "\u3000a\u3000",
  ])("rejects invalid code points or normalized bounds %j", (q) =>
    expect(validQueryText(q)).toBe(false),
  );
  it("preserves API structural, text and cursor validation precedence", () => {
    expect(
      searchQuery({ q: "a", publisher: "bad slug", cursor: "" }).issue,
    ).toContain("valid category");
    expect(searchQuery({ q: "a", cursor: "" }).issue).toContain("2 to 200");
    expect(searchQuery({ q: "news", cursor: "" }).issue).toContain(
      "link is invalid",
    );
  });
  it("binds opaque cursors to exact query and filters and resets them explicitly", () => {
    const values = {
      q: '"fuel subsidy" -petrol & more',
      category: "politics",
      publisher: "punch",
      cursor: "old",
    };
    const url = new URL(searchHref(values, "opaque+/=&"), "https://news.test");
    expect(Object.fromEntries(url.searchParams)).toEqual({
      q: values.q,
      category: "politics",
      publisher: "punch",
      cursor: "opaque+/=&",
    });
    expect(searchHref(values)).not.toContain("cursor");
    expect(searchQuery({ q: "news", cursor: "" }).issue).toBeTruthy();
  });
});
