/** Build first, then generate an offline preview from actual components/styles. */
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";

const frontend = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
);
const stage = process.argv[2] ?? "7.6";
if (!["7.4a", "7.4b", "7.4c", "7.5", "7.6"].includes(stage))
  throw new Error("Expected preview stage 7.4a, 7.4b, 7.4c, 7.5 or 7.6");
const require = createRequire(import.meta.url);
const loaded = new Map();
function sourceModule(filename) {
  if (loaded.has(filename)) return loaded.get(filename).exports;
  const output = ts.transpileModule(fs.readFileSync(filename, "utf8"), {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      esModuleInterop: true,
      jsx: ts.JsxEmit.ReactJSX,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText;
  const loadedModule = { exports: {} };
  loaded.set(filename, loadedModule);
  function localRequire(specifier) {
    // This tool renders already-resolved fixture props; no server API operations run.
    if (specifier === "server-only") return {};
    const base = specifier.startsWith("@/")
      ? path.join(frontend, "src", specifier.slice(2))
      : specifier.startsWith(".")
        ? path.resolve(path.dirname(filename), specifier)
        : null;
    if (!base) return require(specifier);
    const resolved = [base, `${base}.tsx`, `${base}.ts`, `${base}.json`].find(
      (file) => fs.existsSync(file) && fs.statSync(file).isFile(),
    );
    if (!resolved) throw new Error(`Unresolved preview import: ${specifier}`);
    return resolved.endsWith(".json")
      ? JSON.parse(fs.readFileSync(resolved, "utf8"))
      : sourceModule(resolved);
  }
  // Only trusted, checked-in local component source is compiled, never feed/admin input.
  new Function("require", "module", "exports", output)(
    localRequire,
    loadedModule,
    loadedModule.exports,
  );
  return loadedModule.exports;
}
const component = (name) =>
  sourceModule(path.join(frontend, "src/components", `${name}.tsx`));
const { PublicShell } = component("public-shell");
const { FeedPage, PublisherPage, StoryPage } = sourceModule(
  path.join(frontend, "src/lib/news/pages.tsx"),
);
const { QueryFeedback, PageUnavailable } = component("news-pages");
const { LoadingState } = component("news-states");
const { default: NotFound } = sourceModule(
  path.join(frontend, "src/app/not-found.tsx"),
);
const { ApiError } = sourceModule(path.join(frontend, "src/lib/api/client.ts"));
const {
  previewArticles: articles,
  previewStories: stories,
  previewCategories: categories,
  previewNow: now,
} = sourceModule(
  path.join(frontend, "src/lib/news/design-fixtures.test-support.ts"),
);
const ok = (value) => ({ ok: true, value });
const meta = { has_more: false, next_cursor: null };
const navigation = ok({ data: categories, meta });
const articlePage = (rows) =>
  ok({ data: rows, meta: { ...meta, updates_version: "fixture" } });
function feed(base, title, rows = articles, grouped = stories) {
  return React.createElement(FeedPage, {
    state: {
      kind: "ready",
      base,
      title,
      now,
      feed: {
        navigation,
        articles: articlePage(rows),
        stories: ok({ data: grouped, meta }),
      },
    },
  });
}
const examples = {
  home: ["Home", feed("/", "Nigerian news")],
  category: [
    "Category",
    feed(
      "/categories/politics",
      "Politics news",
      articles.filter((a) => a.categories[0].slug === "politics"),
      stories.slice(0, 1),
    ),
  ],
  tag: [
    "Tag",
    feed(
      "/tags/economy",
      "Economy news",
      articles.slice(1, 4),
      stories.slice(1, 3),
    ),
  ],
  publisher: [
    "Publisher",
    React.createElement(PublisherPage, {
      state: {
        kind: "ready",
        publisher: articles[0].publisher,
        navigation,
        articles: articlePage(
          articles.filter((a) => a.publisher.id === articles[0].publisher.id),
        ),
        base: "/publishers/punch",
        now,
      },
    }),
  ],
  story: [
    "Story coverage",
    React.createElement(StoryPage, {
      state: {
        kind: "ready",
        story: {
          data: {
            ...stories[0],
            publisher_count: 4,
            articles: articles
              .slice(0, 4)
              .map((article) => ({ ...article, story_id: stories[0].id })),
          },
          meta,
        },
        navigation,
        base: "/stories/100",
        now,
      },
    }),
  ],
  empty: ["Empty feed", feed("/", "Nigerian news", [], [])],
  unavailable: [
    "Unavailable",
    React.createElement(PageUnavailable, {
      title: "News unavailable",
      error: new ApiError("network"),
      restart: "/",
    }),
  ],
  invalid: [
    "Invalid request",
    React.createElement(QueryFeedback, { restart: "/" }),
  ],
  missing: ["Not-found component", React.createElement(NotFound)],
  loading: ["Loading component", React.createElement(LoadingState)],
  long: [
    "Long Unicode title",
    feed(
      "/categories/politics",
      "Politics news",
      [
        {
          ...articles[0],
          title:
            "\u1ecc\u0300y\u1ecd\u0301: " +
            "A longer perspective on community news and shared priorities. ".repeat(
              5,
            ),
        },
      ],
      stories,
    ),
  ],
};
const cssDirectory = path.join(frontend, ".next/static/chunks");
if (!fs.existsSync(cssDirectory))
  throw new Error(
    "Run the production frontend build before generating the preview.",
  );
let css = fs
  .readdirSync(cssDirectory)
  .filter((file) => file.endsWith(".css"))
  .map((file) => fs.readFileSync(path.join(cssDirectory, file), "utf8"))
  .join("\n");
if (!css || /url\(\s*["']?https?:/i.test(css))
  throw new Error("Expected local, self-contained production styles.");
if (["7.4b", "7.4c", "7.5", "7.6"].includes(stage)) {
  const { PublisherHandoff } = component("publisher-handoff");
  examples.handoff = [
    "Publisher handoff (manual preview)",
    React.createElement(PublisherHandoff, {
      article: articles[0],
      resolvedAt: now,
    }),
  ];
}
if (["7.4c", "7.5", "7.6"].includes(stage)) {
  const font = fs.readFileSync(
    path.join(
      frontend,
      "public/fonts/plus-jakarta-sans/PlusJakartaSans-Variable.ttf",
    ),
  );
  css = css.replace(
    /url\(\s*["']?\/fonts\/plus-jakarta-sans\/PlusJakartaSans-Variable\.ttf["']?\s*\)/g,
    `url(data:font/ttf;base64,${font.toString("base64")})`,
  );
  if (!css.includes("data:font/ttf;base64,"))
    throw new Error("Expected the bundled production font");
  const { FeedDensity } = component("feed-density");
  const { HeadlineList, StoryList } = component("headline-list");
  for (const density of ["compact", "comfortable"]) {
    examples[`density-${density}`] = [
      `${density} density (server-rendered fixture)`,
      React.createElement(
        FeedDensity,
        { initialDensity: density },
        React.createElement(StoryList, {
          id: "top-stories",
          title: "Top stories",
          stories,
          now,
        }),
        React.createElement(HeadlineList, {
          id: "latest",
          title: "Latest headlines",
          articles,
          now,
        }),
      ),
    ];
  }
}
if (["7.5", "7.6"].includes(stage)) {
  const { SearchPage } = sourceModule(
    path.join(frontend, "src/lib/news/search.tsx"),
  );
  const values = {
    q: '"fuel subsidy" -petrol',
    category: "politics",
    publisher: "punch",
  };
  const searchState = { navigation, now, idle: false };
  examples.search = [
    "Search results",
    React.createElement(SearchPage, {
      values,
      state: { ...searchState, results: ok({ data: articles, meta }) },
    }),
  ];
  examples["search-empty"] = [
    "Search empty",
    React.createElement(SearchPage, {
      values,
      state: { ...searchState, results: ok({ data: [], meta }) },
    }),
  ];
  examples["search-idle"] = [
    "Search form without scripts",
    React.createElement(SearchPage, {
      values: { q: "" },
      state: { ...searchState, idle: true, results: null },
    }),
  ];
  examples["search-rate-limit"] = [
    "Search rate limit",
    React.createElement(SearchPage, {
      values,
      state: {
        ...searchState,
        results: {
          ok: false,
          error: new ApiError(
            "problem",
            429,
            { status: 429, code: "rate_limited" },
            5,
          ),
        },
      },
    }),
  ];
}
if (stage === "7.6") {
  const { ProgressiveList } = component("progressive-list");
  examples.pagination = [
    "Independent feed cursors (no scripts)",
    React.createElement(FeedPage, {
      cursor: "articles-current",
      storiesCursor: "stories-current",
      state: {
        kind: "ready",
        base: "/",
        title: "Nigerian news",
        now,
        feed: {
          navigation,
          articles: ok({
            data: articles,
            meta: {
              has_more: true,
              next_cursor: "articles-next",
              updates_version: "fixture",
            },
          }),
          stories: ok({
            data: stories,
            meta: { has_more: true, next_cursor: "stories-next" },
          }),
        },
      },
    }),
  ];
  examples["search-pagination"] = [
    "Search continuation (no scripts)",
    React.createElement(ProgressiveList, {
      scope: {
        kind: "search",
        query: {
          q: '"fuel subsidy" -petrol',
          category: "politics",
          publisher: "punch",
        },
      },
      initial: {
        kind: "articles",
        data: articles,
        meta: { has_more: true, next_cursor: "opaque-next-page" },
      },
      base: "/search",
      cursor: "current-page",
      now,
      id: "search-results",
      title: "Search results",
    }),
  ];
}
const destination = path.resolve(
  frontend,
  `../docs/evidence/phase7/stage${stage}/preview`,
);
fs.mkdirSync(destination, { recursive: true });
const escape = (text) =>
  text
    .replaceAll("&", "&amp;")
    .replaceAll('"', "&quot;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
for (const [name, [label, page]] of Object.entries(examples)) {
  const body = renderToStaticMarkup(
    React.createElement(PublicShell, null, page),
  );
  fs.writeFileSync(
    path.join(destination, `${name}.html`),
    `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NaijaNews - ${escape(label)} fixture preview</title><style>${css}</style></head><body>${body}</body></html>`,
  );
}
const links = Object.entries(examples)
  .map(
    ([name, [label]]) =>
      `<a href="${name}.html" target="news-preview">${escape(label)}</a>`,
  )
  .join(" ");
fs.writeFileSync(
  path.join(destination, "index.html"),
  `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NaijaNews UI review - fixture content</title><style>
body{margin:0;padding:24px;background:#faf9f6;color:#111827;font:15px/1.5 system-ui}a{color:#006b3f;display:inline-block;padding:8px}h1{margin:0 0 8px}nav{margin:16px 0}label{display:inline-block;padding:10px;background:white;margin-right:10px;cursor:pointer}input{margin-left:8px}iframe{display:block;height:1100px;border:1px solid #e5e7eb;background:white;max-width:none}.preview-area{overflow:auto;max-width:100%;margin-top:20px}#phone:checked~.preview-area iframe{width:360px}#tablet:checked~.preview-area iframe{width:768px}#desktop:checked~.preview-area iframe{width:1440px}:focus-visible{outline:3px solid #006b3f;outline-offset:3px}
</style></head><body><h1>NaijaNews / design review</h1><p>Fixture content only. These are actual server-rendered components and production CSS, not live news. Article links are illustrative. Select a page and viewport; use browser zoom at 200% for manual review. The not-found example previews its component, not the framework's known failing no-JS 404 response.</p><nav aria-label="Preview pages">${links}</nav><input type="radio" name="viewport" id="phone"><label for="phone">360px / phone</label><input type="radio" name="viewport" id="tablet"><label for="tablet">768px / tablet</label><input type="radio" name="viewport" id="desktop" checked><label for="desktop">1440px / desktop</label><div class="preview-area"><iframe name="news-preview" title="NaijaNews fixture design preview" src="home.html"></iframe></div></body></html>`,
);
process.stdout.write(
  `Generated ${Object.keys(examples).length} self-contained UI previews: ${destination}\n`,
);
