import { describe, expect, it } from "vitest";
import fixtures from "./category-icon-fixtures.json";
import {
  articleCategory,
  categoryColor,
  categoryLetters,
  storyCategory,
} from "./category-icon";

describe("category icon contract", () => {
  it.each(fixtures)("$name → $expected", ({ name, expected }) => {
    expect(categoryLetters(name)).toBe(expected);
  });

  it("selects the API's first category without changing order or using a filter", () => {
    const politics = { id: 1, slug: "politics", name: "Politics" };
    const business = { id: 2, slug: "business", name: "Business" };
    expect(articleCategory({ categories: [politics, business] })).toBe(
      politics,
    );
    expect(articleCategory({ categories: [] })).toBeNull();
    expect(
      storyCategory({
        lead_article: {
          id: 1,
          title: "News",
          summary: null,
          url: "https://example.com/news",
          published_at: "2026-11-14T12:00:00Z",
          story_id: 1,
          image: null,
          categories: [business],
          tags: [],
          publisher: {
            id: 1,
            slug: "paper",
            name: "Paper",
            website_url: "https://example.com",
          },
        },
      }),
    ).toBe(business);
    expect(categoryColor(politics.slug)).toBe(categoryColor("politics"));
    expect(categoryColor()).toBe("#374151");
  });
});
