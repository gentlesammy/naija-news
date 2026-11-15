# ADR 0015: Public search form and publisher autocomplete

Date: 2026-11-15. Status: Stage 7.5 implemented locally; browser acceptance remains
pending. [Verification](../phase-7-stage-7.5.md) records results and inherited gates.

## Context

Phase 5 already supplies ranked article search, publisher literal-prefix/fuzzy
matching, signed cursors and a shared 30/minute query quota. Phase 7.5 consumes those
contracts through the generated-type client, using the Stage 7.4c news-wire UI.
Flask/PostgreSQL remain the validation, folding, syntax, eligibility and ranking
authorities. No backend/schema/migration or dependency change is required.

## Decision

Use a dynamic /search page and labelled native GET form with q/category/publisher.
Search is available from primary navigation. Initial requests without q render the
form and categories without a dedicated query call. Submitted searches render API
articles on the server, through the existing headline/density/handoff components.

The URL parser rejects unknown/repeated keys and invalid filters, then checks NFC
text bounds/controls before cursor syntax, matching the API's precedence. It uses
Python's Unicode whitespace set for bounds, not JavaScript trim's different set.
Keep submitted q text unchanged through API requests and continuation links;
do not accent-fold, parse phrases/exclusions, re-rank or implement fuzzy matching
in JavaScript. SQL-dependent invalid queries are delegated to the existing API.

Form fields omit the cursor, so changing inputs starts a fresh traversal. Next and
restart links preserve exact q and both filters through URLSearchParams. Empty
optional fields mean no filter. A category absent from the first discovery page
retains its literal slug option; that is not proof the category is missing. API
404 filter errors render a correction state on the existing search page, rather
than claiming that the search route itself is absent. API failures replace the
result view; no old/new ranked pages are merged.

Publisher selection has a native short-name field usable without scripts. A
separate, nameless Find publisher combobox is added only after matching hydration;
choosing a suggestion copies the API publisher slug into the native GET field.
Typing a name is a literal publisher query, not an article search operator. Use
the shared browser-safe fixed publishers operation with limit 5. The server-only
origin adapter remains private. No new URL proxy, credentials or caller headers.

Autocomplete starts after a 400 ms debounce, with at least two seconds between
browser-module request starts. Abort obsolete work, and use a generation guard
when transports ignore abort. Blur, Escape, unmount and selection cancel pending
work. Arrow keys wrap, Enter selects a canonical slug, pointer selection retains
input focus, and active options scroll into view. Empty/error/closed states are
announced without moving focus automatically when results arrive.

A browser-memory query gate records pacing and Retry-After deadlines only, not
queries, publishers or browsing history. Search-page 429/503 guidance initializes
that autocomplete cooldown. Query edits cannot bypass it. Expiry enables an
explicit retry; it never sends a background retry. Missing Retry-After defaults
to 60 seconds for 429 or five for 503. Large valid waits do not overflow browser
timers into immediate retries. The API still enforces the actual shared socket-IP
quotas across clients/tabs/server traffic; this UI pacing is not a quota fallback
or proof that all traffic stays below 30/minute. Native GET submissions remain user
actions, with wait guidance shown after rate/service errors.

Search HTML is no-store/noindex/nofollow/no-referrer; API requests stay unconditional
no-store. No response cache, live article-query requests per keystroke, load-more
state, polling or revalidation receiver is introduced. Those interactions remain
later stages. Ordinary pagination is usable without JavaScript. All search terms,
publisher names and article text render as escaped text.

## Evidence and remaining gates

New tests cover query/Unicode/precedence, GET forms, API errors, exact filter/cursor
bindings, safe text/handoff links, debounce, cancellation/late responses, keyboard/
pointer selection and rate-limit recovery. Production HTTP fixtures prove visible
results/form/empty/error/manual navigation and protective headers. Old verification
artifacts and executed milestone descriptions remain unchanged.

Browser sandbox initialization still fails before discovery, so real browser/
assistive/zoom review remains pending. Mocked APIs do not remeasure SQL search
performance, production quota saturation or migration rollout. Existing dynamic404,
performance/security, hosted CI and owner sign-off findings remain visible.
