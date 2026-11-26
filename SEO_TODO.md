# NaijaNews SEO launch checklist

**First priority:** make a useful Nigerian news coverage page easy to find, share and revisit. A reader landing on a story should immediately see which event it covers, which Nigerian outlets reported it, when they reported it and where to read each original. That is the search value NaijaNews can deliver with headlines and short excerpts.

This backlog reflects the local checkout on 26 November 2026. P0 covers launch readiness, P1 covers the first month after launch and P2 covers ongoing improvement. Owners below are proposed roles. Close a checkbox with a URL, test result or dated review. Live rankings, indexing and traffic need a production baseline.

## P0 · Decide which URLs belong in search

| Route | Indexing decision to implement or verify | Evidence to collect |
| --- | --- | --- |
| `/` | Index the canonical homepage when populated. Describe Nigerian news coverage and surface links to active sections and story clusters. | Raw HTML contains the main heading, headlines, publisher names and working links. |
| `/categories/[slug]` | Index populated, useful first pages with distinct section titles and context. | Politics and Business resolve to separate self-canonicals and describe their own coverage. |
| `/tags/[slug]` | Index curated, unambiguous topic hubs with sustained coverage. Review aliases, thin topics and empty combinations before inclusion. | Sample a person, place and ambiguous term. Confirm each indexed page has a clear subject and useful results. |
| `/stories/[id]` | Prioritize live clusters that let readers compare reporting. Review single-source and near-identical clusters for index eligibility. Keep the stable story ID as the share target. | Two distinct events have distinct titles and URLs. A multi-outlet event shows the sources in server HTML. |
| `/publishers/[slug]` | Index active, populated source profiles. Identify the official outlet and describe the coverage available through NaijaNews. | Verified source identity, distinct description and recent attributed headlines. |
| `/search`, `/out/[id]` | Preserve existing noindex/nofollow. Share the relevant coverage hub or the original publisher URL. | Inspect HTML and response headers on valid, empty and missing cases. Keep search terms and handoff IDs out of sitemaps. |
| Cursor URLs, including `stories_cursor` | Preserve noindex on transient pagination and crawlable native Next page links. Make important stories discoverable from stable pages and the sitemap. | With JavaScript off, follow each pager, expire a cursor and recover via its restart link. |
| Admin, APIs, docs, health and internal routes | Exclude from discovery and sitemaps. Review `X-Robots-Tag` for publicly reachable non-HTML responses. Preserve existing authentication and ingress denials. | Public origin serves only the intended surfaces. Check anonymous responses and sitemap membership. |

- [ ] **SEO + frontend:** implement one eligibility decision shared by metadata and sitemap generation. Exercise populated, valid-empty, removed and temporarily unavailable states. A temporary upstream error must not trigger permanent removal or broad sitemap churn.
- [ ] **Platform:** choose the production HTTPS origin and require a valid `SITE_URL` at deployment. The current helper omits canonicals when it is unset. Test HTTP and alternate-host redirects to the preferred host in one hop, retaining valid paths. Compare canonical, internal links, sitemap URLs and `og:url` at the public edge. Keep preview environments access-controlled.
- [ ] **Frontend:** resolve Phase 7’s five missing-resource cases whose 404 message was absent from no-JavaScript HTML. Check actual HTTP status and visible recovery links on category, tag, publisher, story and handoff misses. Confirm outages produce a recoverable failure and missing content never quietly returns an indexable success page. [Phase 7 evidence](docs/phase-7-verification.md)
- [ ] **Editorial + backend:** define URL outcomes for a cluster merge, split, publisher opt-out and 180-day article expiry. Permanently redirect an old cluster only when there is a genuine equivalent. Remove gone URLs from sitemaps and internal links, refresh cached pages and verify hidden items disappear from snippets, markup and previews. Test a cluster that retains eligible members.

## P0 · Make eligible pages discoverable

- [ ] **Frontend + platform:** serve a production `/robots.txt` with the absolute sitemap location. Allow public pages, preview images and rendering assets to be fetched. Keep noindex-bearing public routes crawlable so a crawler can read the directive. Test production and staging independently.
- [ ] **Backend + frontend:** publish an XML sitemap of eligible, canonical, same-origin 200 URLs. Start with the homepage and curated sections. Enumerate eligible story and publisher URLs through a bounded, reviewed public API contract if existing discovery cannot cover them. Keep database access in the backend and expiring navigation tokens out of URLs submitted to search engines.
- [ ] **Platform:** validate XML escaping, deduplication, removals and meaningful `lastmod` values. A coverage addition can change a story’s modification time. A poll or sitemap rebuild alone cannot. Partition by type and shard before 50,000 URLs or 50 MB uncompressed per sitemap. Submit the sitemap index after domain verification. [Google sitemap guidance](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap)
- [ ] **Frontend + SEO:** sample the homepage → section → story → original-source journey using HTML links with descriptive anchor text. Verify links between relevant stories, tags and publishers. Identify sitemap-only pages and link useful hubs from the pages readers already visit. Keep the approved ID-based handoff and manual Continue path.

## P0 · Search snippets and social media meta tags

- [ ] **SEO + editorial:** define a unique title, visible H1 and concise description for each eligible template. Example category title: `Nigerian politics headlines | NaijaNews`. For a cluster, use the specific event and describe the outlets or coverage actually visible. Avoid repeating a generic “breaking news today” description or claiming exclusive reporting. Review mobile truncation and Nigerian names with diacritics.
- [ ] **Frontend:** extend the existing `newsMetadata` helper using the page’s existing server-side read. Return one consistent set of tags in the initial HTML for an anonymous unfurl request. Prevent global defaults from giving search, errors, admin or handoff pages an unrelated story card. [Current metadata helper](frontend/src/lib/news/route-state.ts)

| Social tag | Required work for eligible landing pages |
| --- | --- |
| `og:title`, `og:description` | Write a readable headline and a factual reason to open this particular page. |
| `og:type`, `og:url` | Use `website` for the current aggregation and coverage pages. Supply the absolute clean canonical URL. |
| `og:site_name`, `og:locale` | Use the approved NaijaNews brand and confirm the English (Nigeria) locale, `en_NG`, against the page language. |
| `og:image`, `og:image:width`, `og:image:height`, `og:image:type`, `og:image:alt` | Design a first-party branded card, for example a 1200 × 630 PNG. Serve its absolute public HTTPS URL, actual dimensions, MIME type and descriptive alt text. Keep text inside a crop-safe area. |
| `twitter:card`, `twitter:title`, `twitter:description` | Set `summary_large_image` for a suitable card and supply page-specific text. |
| `twitter:image`, `twitter:image:alt`, `twitter:site` | Use the approved card and matching alt text. Add the site handle only after the owner verifies it. |

- [ ] **Design + editorial:** produce a site-owned fallback and review a topic-specific variant on a small screen. Keep publisher imagery retired under ADR 0011. Coverage cards must identify NaijaNews as the aggregation service and avoid implying an outlet endorsed the page. [Open Graph protocol](https://ogp.me/) · [X large-image cards](https://developer.x.com/en/docs/x-for-websites/cards/overview/summary-card-with-large-image)
- [ ] **QA:** capture raw head markup and real preview screenshots for home, category, tag, publisher and story examples. Test WhatsApp, Facebook, LinkedIn and X, including a long headline and an updated cluster. Check card fetches anonymously return 200 and the correct image MIME type. Record cache refresh behaviour and check that a handoff or missing story never inherits another event’s title or image.

## P0 · Earn trust and pass mobile release checks

- [ ] **Owner + editorial:** publish linked About, contact, corrections and publisher removal information. Explain ownership, how feeds are approved, how clusters are formed, how outlets are credited and how sponsorship is disclosed. Verify the monitored contact address and run a correction from intake through public-page refresh. Align excerpt permissions with the owner’s pre-launch review.
- [ ] **Editorial:** label source publication time separately from updates to NaijaNews coverage. Show an unambiguous date and time zone in accessible markup, with an absolute timestamp behind relative times. Sample stale feeds, syndicated headlines and false merges before promoting a cluster.
- [ ] **Frontend + platform:** reproduce the Phase 7 mobile Lighthouse results (Performance 68–80 across twelve samples). Profile server response time, primary content paint, hydration and local fonts on representative templates. Re-run the production mobile suite against the project targets of Performance ≥90 and Accessibility ≥95. Preserve keyboard navigation, readable contrast and stable headline rows. [Acceptance ledger](docs/phase-7-verification.md)
- [ ] **QA:** crawl a representative production build through nginx with JavaScript disabled and enabled. Compare title, description, canonical, robots, social tags, language, headings, links and HTTP status. Include fresh, empty, removed, paginated and dependency-failure fixtures. Record failures by template and repeat on the chosen public host before submitting URLs.

## P1 · First month after launch

- [ ] **SEO + owner, launch day:** verify the domain in Google Search Console and Bing Webmaster Tools, submit the sitemap and inspect one real URL per eligible template. Record selected canonical, index eligibility, crawl date and exclusions. Check that search and handoff pages stay excluded. Assign an owner for crawl errors and indexing alerts.
- [ ] **Frontend + SEO, week 1:** add accurate JSON-LD where visible content supports it. Start with homepage `WebSite` and `Organization` (verified identity and owned profiles), then `BreadcrumbList` for visible navigation. Validate markup and rendered values. Reserve `NewsArticle` and a news sitemap for a future eligible original-reporting product. The existing `news_sitemap` adapter reads publisher feeds.
- [ ] **Editorial + SEO, weeks 1–2:** map Nigerian reader intent to existing landing pages, e.g. national politics to a category, CBN to a curated entity hub and a specific rate decision to its story cluster. Check actual search results, source coverage and Search Console queries. Consolidate competing hubs, preserve local spelling and aliases, and prioritize gaps where NaijaNews can show several perspectives.
- [ ] **SEO + publisher relations, weeks 2–4:** invite approved outlets to verify source profiles and flag attribution issues. Share timely multi-outlet coverage through owned social accounts and relevant editorial contacts. Track earned references and aggregate referral trends without adding outbound-click tracking to v1.
- [ ] **SEO, week 4:** review Google News and Discover eligibility against the live content and editorial policies. Evaluate large preview imagery only where a relevant, rights-cleared image exists. Keep the branded social fallback separate from editorial image eligibility. Record actual appearance data when available. [Google Discover guidance](https://developers.google.com/search/docs/appearance/google-discover)

## P2 · Measure and maintain

| Cadence and owner | Checklist | Evidence or decision |
| --- | --- | --- |
| Weekly · SEO | [ ] Compare submitted vs indexed eligible URLs by template, canonical mismatches, soft 404s, crawl failures and discovery lag for a sample of new stories. | Triage affected examples against source eligibility, status, internal links and sitemap history. |
| Weekly · Editorial | [ ] Review organic clicks, impressions and CTR by query and landing template for Nigeria and mobile. Separate branded queries from topic discovery. | Compare comparable periods and annotate major news events. Improve the heading or coverage on pages with recurring demand. |
| Weekly · Platform | [ ] Check aggregate ingress 429/5xx rates, sitemap fetches, feed freshness and cache invalidation lag. Investigate shared API quota pressure during crawls. | Record the failing route and time window. Preserve existing quota and privacy controls. |
| Monthly · Frontend | [ ] Review mobile field Core Web Vitals where enough data exists. Target p75 LCP ≤2.5 s, INP ≤200 ms and CLS ≤0.1. | Compare field data with lab traces, prioritise failing templates and remeasure after release. [Core Web Vitals](https://web.dev/articles/vitals) |
| Monthly · SEO lead | [ ] Establish the first 28-day baseline, then agree targets for eligible-page indexing, non-brand organic clicks and useful story coverage with the owner. | Maintain a dated scorecard with baseline, target, actual, owner and next action. Record unavailable data explicitly. |
| Each release · QA | [ ] Repeat canonical, sitemap, metadata, social image, removal and no-JavaScript checks after route, taxonomy, domain or visibility changes. | Attach sampled URLs and before/after results to the release review. |

Project references: [Architecture](architecture.md) · [Repository conventions](AGENTS.md) · [README](README.md) · [Public frontend handoff](docs/phase-7-handoff.md) · [Deployment plan](milestone9_plan.md).
