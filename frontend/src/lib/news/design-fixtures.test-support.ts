import type { components } from "@/lib/api/schema";
import { article as baseArticle } from "@/lib/api/fixtures.test-support";

/** Design-only fixtures. No page, service or production data loader imports this module. */
export const previewNow = Date.parse("2026-11-15T10:00:00Z");
export const previewCategories: components["schemas"]["Category"][] = [
  ["politics", "Politics"],
  ["business", "Business"],
  ["economy", "Economy"],
  ["technology", "Technology"],
  ["sports", "Sports"],
  ["health", "Health"],
  ["world", "World"],
  ["entertainment", "Entertainment"],
].map(([slug, name], index) => ({ id: index + 1, slug, name }));
const publishers: components["schemas"]["Publisher"][] = [
  "Punch",
  "Vanguard",
  "Channels TV",
  "Nairametrics",
].map((name, index) => ({
  id: index + 1,
  slug: name.toLowerCase().replaceAll(" ", "-"),
  name,
  website_url: `https://publisher.example/${index + 1}`,
}));
const reports = [
  [
    "A new chapter for Nigeria's cities: the transport plans connecting communities",
    "A closer look at proposed transport links and what they could mean for everyday journeys.",
  ],
  [
    "Small businesses find new opportunities in a changing digital economy",
    "Local entrepreneurs explore new ways to connect with customers and grow their businesses.",
  ],
  [
    "What the latest economic outlook means for households",
    "Reporting from several outlets puts the numbers and everyday decisions in context.",
  ],
  [
    "The young innovators building technology for local challenges",
    "Across the country, developers are turning familiar problems into practical ideas.",
  ],
  [
    "A weekend of sport brings new talent into the spotlight",
    "The performances, perspectives and stories behind the results.",
  ],
  [
    "Community health programmes put prevention at the centre of care",
    "Health reporters examine how local initiatives could make services easier to reach.",
  ],
  [
    "Regional cooperation opens a fresh conversation on trade",
    "Different perspectives on the conversations shaping the wider region.",
  ],
  [
    "Nigeria's creative voices reach an audience beyond borders",
    "Meet the ideas and collaborations behind a growing cultural conversation.",
  ],
];
export const previewArticles: components["schemas"]["Article"][] = reports.map(
  ([title, summary], index) => ({
    ...baseArticle,
    id: 200 + index,
    story_id: 100 + index,
    title,
    summary,
    url: `https://publisher.example/report/${index + 1}`,
    published_at: new Date(previewNow - (index + 1) * 9 * 60000).toISOString(),
    publisher: publishers[index % publishers.length],
    categories: [previewCategories[index]],
    tags: [
      {
        id: index + 1,
        slug: previewCategories[index].slug,
        name: previewCategories[index].name,
        kind: "topic",
      },
    ],
  }),
);
export const previewStories: components["schemas"]["Story"][] = previewArticles
  .slice(0, 5)
  .map((article, index) => ({
    id: article.story_id,
    lead_article: article,
    publisher_count: [6, 4, 3, 5, 2][index],
    score: 10 - index,
    last_updated_at: article.published_at,
    other_outlets: publishers
      .filter((p) => p.id !== article.publisher.id)
      .slice(0, 3),
  }));
