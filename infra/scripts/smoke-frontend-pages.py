"""Production-mode HTTP smoke with a loopback-only fixture API; no development data.

Build frontend first, then run: python infra/scripts/smoke-frontend-pages.py
This is an SSR/protocol check, not browser, axe, SQL, or full Phase 7 acceptance.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import socket
import subprocess
import time
from datetime import UTC, datetime
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"


class VisibleHTML(HTMLParser):
    """Ignore script payloads and hidden Suspense content: no JS moves it into view."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[tuple[str, bool]] = []
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        }:
            return
        hidden = tag in {"script", "style", "template"} or any(
            key == "hidden" for key, _ in attrs
        )
        self.stack.append((tag, hidden or any(blocked for _, blocked in self.stack)))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data: str) -> None:
        if not any(blocked for _, blocked in self.stack):
            self.text.append(data)


def visible_text(html: str) -> str:
    parser = VisibleHTML()
    parser.feed(html)
    return " ".join(parser.text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage",
        choices=["7.3-7.4", "7.4a", "7.4b", "7.4c", "7.5", "7.6", "7.7-7.8", "7.10"],
        default="7.10",
    )
    stage = parser.parse_args().stage
    source_loader = """
const fs = require('node:fs');
const ts = require('typescript');
const source = fs.readFileSync('src/lib/api/fixtures.test-support.ts', 'utf8');
const output = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText;
const moduleValue = {exports: {}};
new Function('module', 'exports', output)(moduleValue, moduleValue.exports);
process.stdout.write(JSON.stringify(moduleValue.exports));
"""
    fixtures = json.loads(
        subprocess.check_output(["node", "-e", source_loader], cwd=FRONTEND)
    )
    article, category, story = (
        fixtures[name] for name in ("article", "category", "story")
    )
    # Local fixture destination only; the runner never follows publisher links.
    article = {**article, "url": "http://127.0.0.1:9/fixture-publisher-report"}
    story = {**story, "lead_article": article}
    if stage in {"7.4c", "7.5", "7.6", "7.7-7.8", "7.10"}:
        story["other_outlets"] = [
            {
                **fixtures["publisher"],
                "id": 2,
                "slug": "fixture-outlet",
                "name": "Fixture second outlet",
            }
        ]
    rows = [
        {**article, "id": 100 + i, "title": f"Coverage report {i + 1}"}
        for i in range(45)
    ]
    requests: list[str] = []
    guard = Lock()
    mode = {"fail_stories": False}
    meta = {"has_more": False, "next_cursor": None}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: object) -> None:
            pass

        def do_GET(self) -> None:
            with guard:
                requests.append(self.path)
            parsed = urlsplit(self.path)
            query = parse_qs(parsed.query)
            cursor = query.get("cursor", [None])[0]
            status = 200
            content_type = "application/json"
            if parsed.path == "/api/v1/categories":
                body = {"data": [category], "meta": meta}
            elif parsed.path == "/api/v1/search":
                q = query.get("q", [""])[0]
                if q in {"quota", "busy"}:
                    status = 429 if q == "quota" else 503
                    body = {
                        "status": status,
                        "code": "rate_limited"
                        if status == 429
                        else "service_unavailable",
                    }
                elif query.get("publisher") == ["inactive"]:
                    status = 404
                    body = {"status": 404, "code": "not_found"}
                elif q in {"!!", "-negative-only"} or cursor == "expired":
                    status = 400
                    body = {
                        "status": 400,
                        "code": "invalid_cursor"
                        if cursor == "expired"
                        else "invalid_search_query",
                    }
                else:
                    body = {
                        "data": []
                        if q == "empty"
                        else [{**article, "title": "Second search result", "id": 11}]
                        if cursor
                        else [article],
                        "meta": meta
                        if cursor or q == "empty"
                        else {"has_more": True, "next_cursor": "search-page2"},
                    }
            elif parsed.path == "/api/v1/tags/oyo":
                body = {"data": fixtures["tag"], "meta": {}}
            elif parsed.path == "/api/v1/publishers/punch":
                body = {"data": fixtures["publisher"], "meta": {}}
            elif parsed.path == "/api/v1/stories" and not mode["fail_stories"]:
                if stage in {"7.6", "7.7-7.8", "7.10"} and cursor not in {
                    None,
                    "stories-page2",
                }:
                    status = 400
                    body = {"status": 400, "code": "invalid_cursor"}
                else:
                    body = {
                        "data": [
                            {
                                **story,
                                "id": 6,
                                "lead_article": {
                                    **article,
                                    "id": 40,
                                    "story_id": 6,
                                    "title": "Ranked story page two",
                                },
                            }
                        ]
                        if stage in {"7.6", "7.7-7.8", "7.10"} and cursor
                        else [story],
                        "meta": {"has_more": True, "next_cursor": "stories-page2"}
                        if stage in {"7.6", "7.7-7.8", "7.10"} and not cursor
                        else meta,
                    }
            elif parsed.path.startswith("/api/v1/articles/"):
                raw_id = parsed.path.rsplit("/", 1)[1]
                if raw_id == "4":
                    body = {"data": article, "meta": {}}
                elif raw_id in {"429", "503"}:
                    status = int(raw_id)
                    body = {
                        "status": status,
                        "code": "rate_limited"
                        if status == 429
                        else "service_unavailable",
                    }
                elif raw_id == "7":
                    body = {
                        "data": {**article, "id": 7, "url": "javascript:alert(1)"},
                        "meta": {},
                    }
                elif raw_id == "8":
                    body = {"data": {**article, "id": 9}, "meta": {}}
                else:
                    status = 404
                    body = {"status": 404, "code": "not_found"}
            elif parsed.path == "/api/v1/articles":
                if stage in {"7.6", "7.7-7.8", "7.10"} and cursor not in {
                    None,
                    "articles-page2",
                }:
                    status = 400
                    body = {"status": 400, "code": "invalid_cursor"}
                else:
                    body = {
                        "data": [
                            {**article, "id": 12, "title": "Older article page two"}
                        ]
                        if stage in {"7.6", "7.7-7.8", "7.10"} and cursor
                        else [article],
                        "meta": {
                            **(
                                {"has_more": True, "next_cursor": "articles-page2"}
                                if stage in {"7.6", "7.7-7.8", "7.10"} and not cursor
                                else meta
                            ),
                            "updates_version": "baseline",
                        },
                    }
            elif parsed.path == "/api/v1/stories/5":
                if cursor not in {None, "story5-page2", "story5-page3"}:
                    status = 400
                    body = {"status": 400, "code": "invalid_cursor"}
                else:
                    start = (
                        20
                        if cursor == "story5-page2"
                        else 40
                        if cursor == "story5-page3"
                        else 0
                    )
                    body = {
                        "data": {**story, "articles": rows[start : start + 20]},
                        "meta": {
                            "has_more": start < 40,
                            "next_cursor": f"story5-page{2 if start == 0 else 3}"
                            if start < 40
                            else None,
                        },
                    }
            elif parsed.path == "/api/v1/stories":
                status = 503
                body = {"status": 503, "code": "service_unavailable"}
            else:
                status = 404
                body = {"status": 404, "code": "not_found"}
            if status != 200:
                content_type = "application/problem+json"
            encoded = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(encoded)))
            if status in {429, 503}:
                self.send_header("Retry-After", "5")
            self.end_headers()
            self.wfile.write(encoded)

    api = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=api.serve_forever, daemon=True).start()
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    env = os.environ.copy()
    env.update(
        API_INTERNAL_URL=f"http://127.0.0.1:{api.server_port}",
        SITE_URL="https://news.fixture.example",
        NODE_ENV="production",
    )
    log_path = ROOT / "backend/test-results/phase7-pages-production.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, object]] = []
    known_failures: list[str] = []
    response_headers: dict[str, str] = {}
    server = None
    try:
        with log_path.open("w", encoding="utf-8") as log:
            server = subprocess.Popen(
                [
                    "node",
                    "node_modules/next/dist/bin/next",
                    "start",
                    "--hostname",
                    "127.0.0.1",
                    "--port",
                    str(port),
                ],
                cwd=FRONTEND,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )

            def get(path: str) -> tuple[int, str, str]:
                req = Request(
                    f"http://127.0.0.1:{port}{path}",
                    headers={
                        "User-Agent": "Stage7-SSR-smoke",
                        "Host": "untrusted-host.example",
                    },
                )
                try:
                    response = urlopen(req, timeout=20)
                except HTTPError as error:
                    response = error
                with response:
                    response_headers.clear()
                    response_headers.update(
                        {key.lower(): value for key, value in response.headers.items()}
                    )
                    return (
                        response.status,
                        response.headers.get("Cache-Control", ""),
                        response.read().decode(),
                    )

            for _ in range(60):
                if server.poll() is not None:
                    raise RuntimeError(f"Owned Next process exited; inspect {log_path}")
                try:
                    get("/")
                    break
                except (OSError, URLError):
                    time.sleep(0.25)
            else:
                raise RuntimeError("Owned Next process did not become ready")

            def check(path: str, expected: int = 200, calls: int | None = None) -> str:
                with guard:
                    requests.clear()
                status, control, html = get(path)
                (
                    ROOT / "backend/test-results" / f"phase7-page-{len(results)}.html"
                ).write_text(html, encoding="utf-8")
                assert status == expected, (path, status, expected)
                assert "no-store" in control, (path, control)
                shell_visible = "<main " in html and "Skip to news content" in html
                if expected == 404 and not shell_visible:
                    known_failures.append(path)
                else:
                    assert shell_visible, path
                assert not re.search(r"<(?:img|svg|canvas)\b", html)
                with guard:
                    seen = list(requests)
                if calls is not None:
                    assert len(seen) == calls, (path, seen, calls)
                results.append(
                    {
                        "path": path,
                        "status": status,
                        "cache_control": control,
                        "api_requests": sorted(seen),
                        "visible_shell": shell_visible,
                        "referrer_policy": response_headers.get("referrer-policy"),
                        "x_robots_tag": response_headers.get("x-robots-tag"),
                    }
                )
                return html

            for path, calls in [
                ("/", 3),
                ("/categories/politics", 3),
                ("/tags/oyo", 4),
                ("/publishers/punch", 3),
            ]:
                html = check(path, calls=calls)
                assert "New report from Oyo" in visible_text(html)
                if stage in {"7.4c", "7.5", "7.6", "7.7-7.8", "7.10"}:
                    assert "Reading density: Cosy" in " ".join(
                        visible_text(html).split()
                    ), path
                    assert 'data-density="cosy"' in html, path
                    assert 'class="story-card' not in html, path
                    if path != "/publishers/punch":
                        assert "Fixture second outlet" in visible_text(html), path
                        assert 'href="/publishers/fixture-outlet"' in html, path
                assert f'href="https://news.fixture.example{path}"' in html
                assert 'target="_blank"' in html and 'rel="noopener noreferrer"' in html
                assert 'href="https://untrusted-host.example' not in html
            reports = set()
            for path in [
                "/stories/5",
                "/stories/5?cursor=story5-page2",
                "/stories/5?cursor=story5-page3",
            ]:
                html = check(path, calls=2)
                reports.update(re.findall(r"Coverage report (\d+)", visible_text(html)))
                assert "outlets reporting" in html
                assert 'href="https://news.fixture.example/stories/5"' in html
            assert len(reports) == 45, len(reports)
            for path in [
                "/categories/absent",
                "/tags/inactive",
                "/publishers/inactive",
                "/stories/6",
            ]:
                html = check(path, expected=404, calls=1)
                assert "noindex" in html
            html = check("/?cursor=a&cursor=b", calls=0)
            assert "Check this page request" in html and "noindex" in html
            html = check("/stories/5?cursor=story6-page2", calls=1)
            assert "Restart from the first page" in html and "noindex" in html
            mode["fail_stories"] = True
            html = check("/", calls=3)
            assert (
                "New report from Oyo" in html
                and "try again in" in html
                and "noindex" in html
            )
            if stage in {"7.4b", "7.4c", "7.5", "7.6", "7.7-7.8", "7.10"}:
                for path, calls, status in [
                    ("/out/4", 1, 200),
                    ("/out/0", 0, 200),
                    ("/out/9007199254740992", 0, 200),
                    ("/out/4?url=https%3A%2F%2Fevil.example", 0, 200),
                    ("/out/4?next=https%3A%2F%2Fevil.example", 0, 200),
                    ("/out/4?returnTo=x&returnTo=y", 0, 200),
                    ("/out/429", 1, 200),
                    ("/out/503", 1, 200),
                    ("/out/7", 1, 200),
                    ("/out/8", 1, 200),
                    ("/out/6", 1, 404),
                ]:
                    html = check(path, expected=status, calls=calls)
                    assert response_headers.get("referrer-policy") == "no-referrer", (
                        path
                    )
                    assert (
                        response_headers.get("x-robots-tag") == "noindex, nofollow"
                    ), path
                    assert "noindex" in html, path
                    visible = visible_text(html)
                    if path == "/out/4":
                        assert (
                            "Every angle. One place." in visible
                            and article["title"] in visible
                        )
                        assert "127.0.0.1" in visible and "Continue now" in visible
                        assert f'href="{article["url"]}"' in html
                        assert 'http-equiv="refresh"' not in html.lower()
                        assert 'aria-label="Advertisement"' not in html
                    else:
                        assert "Continue now" not in visible, path
                        if path in {"/out/429", "/out/503"}:
                            assert "try again in 5 seconds" in visible, path
                    assert "evil.example" not in visible
                # Surface checks above must continue to send headlines to the shared handoff.
                html = check("/stories/5", calls=2)
                assert 'href="/out/4"' in html and 'href="/out/100"' in html
            if stage in {"7.5", "7.6", "7.7-7.8", "7.10"}:
                for path, calls, text in [
                    ("/search", 1, "Enter a query"),
                    ("/search?q=Oyo", 2, "New report from Oyo"),
                    (
                        "/search?q=%E1%BB%8C%CC%80y%E1%BB%8D%CC%81",
                        2,
                        "New report from Oyo",
                    ),
                    (
                        "/search?q=%22fuel+subsidy%22+-petrol&category=politics&publisher=punch",
                        2,
                        "New report from Oyo",
                    ),
                    (
                        "/search?q=Oyo&category=politics&publisher=punch&cursor=search-page2",
                        2,
                        "Second search result",
                    ),
                    ("/search?q=empty", 2, "No matching headlines"),
                    ("/search?q=!!", 2, "Check your search terms"),
                    ("/search?q=-negative-only", 2, "Check your search terms"),
                    (
                        "/search?q=news&publisher=inactive",
                        2,
                        "A search filter is unavailable",
                    ),
                    ("/search?q=quota", 2, "try again in 5 seconds"),
                    ("/search?q=busy", 2, "try again in 5 seconds"),
                    (
                        "/search?q=news&category=politics&publisher=punch&cursor=expired",
                        2,
                        "Restart this search",
                    ),
                    ("/search?q=", 1, "Check this search request"),
                    ("/search?q=a", 1, "Check this search request"),
                    ("/search?q=one&q=two", 1, "Check this search request"),
                    ("/search?q=news&tag=oyo", 1, "Check this search request"),
                    (
                        "/search?q=news&publisher=bad+slug",
                        1,
                        "Check this search request",
                    ),
                    (
                        "/search?q=%3Cscript%3Etext%3C%2Fscript%3E",
                        2,
                        "<script>text</script>",
                    ),
                ]:
                    html = check(path, calls=calls)
                    assert text in " ".join(visible_text(html).split()), (path, text)
                    assert response_headers.get("referrer-policy") == "no-referrer"
                    assert response_headers.get("x-robots-tag") == "noindex, nofollow"
                    assert 'action="/search"' in html and 'method="get"' in html
                    assert 'name="cursor"' not in html
                    assert "<script>text</script>" not in html
                    if path == "/search?q=Oyo":
                        assert 'href="/search?q=Oyo&amp;cursor=search-page2"' in html
                        assert 'href="/out/4"' in html
            if stage in {"7.6", "7.7-7.8", "7.10"}:
                mode["fail_stories"] = False
                for path, calls, text in [
                    ("/?stories_cursor=stories-page2", 3, "Ranked story page two"),
                    (
                        "/?cursor=articles-page2&stories_cursor=stories-page2",
                        3,
                        "Older article page two",
                    ),
                    (
                        "/categories/politics?cursor=articles-page2&stories_cursor=stories-page2",
                        3,
                        "Ranked story page two",
                    ),
                    (
                        "/tags/oyo?stories_cursor=stories-page2",
                        4,
                        "Ranked story page two",
                    ),
                    ("/?stories_cursor=expired", 3, "Restart from the first page"),
                    (
                        "/?stories_cursor=a&stories_cursor=b",
                        0,
                        "Check this page request",
                    ),
                    (
                        "/publishers/punch?stories_cursor=stories-page2",
                        0,
                        "Check this page request",
                    ),
                    (
                        "/stories/5?stories_cursor=stories-page2",
                        0,
                        "Check this page request",
                    ),
                ]:
                    html = check(path, calls=calls)
                    assert text in " ".join(visible_text(html).split()), path
                    assert "Load more" not in visible_text(html), path
                    if path == "/?stories_cursor=stories-page2":
                        assert (
                            'href="/?stories_cursor=stories-page2&amp;cursor=articles-page2"'
                            in html
                        )
                html = check("/", calls=3)
                assert 'href="/?stories_cursor=stories-page2"' in html
                assert 'href="/?cursor=articles-page2"' in html
                assert "Load more" not in visible_text(html)
            static_assets: list[dict[str, object]] = []
            if stage in {"7.4c", "7.5", "7.6", "7.7-7.8", "7.10"}:
                font_path = "/fonts/plus-jakarta-sans/PlusJakartaSans-Variable.ttf"
                with urlopen(
                    f"http://127.0.0.1:{port}{font_path}", timeout=20
                ) as response:
                    font_bytes = response.read()
                    assert response.status == 200
                    assert (
                        font_bytes
                        == (FRONTEND / "public" / font_path.lstrip("/")).read_bytes()
                    )
                    static_assets.append(
                        {
                            "path": font_path,
                            "status": response.status,
                            "bytes": len(font_bytes),
                            "sha256": hashlib.sha256(font_bytes).hexdigest(),
                        }
                    )
            output = (
                ROOT
                / "docs/evidence/phase7"
                / (
                    f"stage{stage}"
                    if stage
                    in {"7.4a", "7.4b", "7.4c", "7.5", "7.6", "7.7-7.8", "7.10"}
                    else "stages7.3-7.4"
                )
                / "http-smoke.json"
            )
            output.parent.mkdir(parents=True, exist_ok=True)
            source_files = sorted(
                set(
                    list((FRONTEND / "src/app").rglob("*.tsx"))
                    + list((FRONTEND / "src/lib/news").rglob("*.ts"))
                    + list((FRONTEND / "src/lib/news").rglob("*.tsx"))
                    + [
                        Path(__file__).resolve(),
                        FRONTEND / "next.config.ts",
                        FRONTEND / "src/components/news-pages.tsx",
                        FRONTEND / "src/lib/article-link.ts",
                        FRONTEND / "src/components/handoff-controls.tsx",
                        FRONTEND / "src/components/publisher-handoff.tsx",
                        FRONTEND / "src/components/brand.tsx",
                        FRONTEND / "src/components/page-intro.tsx",
                        FRONTEND / "src/components/feed-density.tsx",
                        FRONTEND / "src/components/progressive-list.tsx",
                        FRONTEND / "src/components/new-headlines.tsx",
                        FRONTEND / "src/lib/api/news-cache.ts",
                        FRONTEND / "src/lib/revalidation.ts",
                        FRONTEND / "src/app/internal/revalidate/route.ts",
                        FRONTEND / "src/components/publisher-picker.tsx",
                        FRONTEND / "src/components/search-form.tsx",
                        FRONTEND / "src/lib/api/query-gate.ts",
                        FRONTEND / "src/components/news-states.tsx",
                        FRONTEND / "src/app/globals.css",
                        FRONTEND / "scripts/preview-public-ui.mjs",
                        FRONTEND / "src/components/headline-list.tsx",
                        FRONTEND / "src/components/public-shell.tsx",
                        FRONTEND / "src/lib/api/fixtures.test-support.ts",
                    ]
                )
            )
            source_hashes = {
                source.relative_to(ROOT).as_posix(): hashlib.sha256(
                    source.read_text(encoding="utf-8-sig").encode()
                ).hexdigest()
                for source in source_files
            }
            output.write_text(
                json.dumps(
                    {
                        "stage": stage,
                        "recorded_at_utc": datetime.now(UTC).isoformat(),
                        "base_commit": subprocess.check_output(
                            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
                        ).strip(),
                        "source_sha256_utf8_lf": source_hashes,
                        "asset_sha256": {
                            source.relative_to(ROOT).as_posix(): hashlib.sha256(
                                source.read_bytes()
                            ).hexdigest()
                            for source in sorted(
                                (FRONTEND / "public/fonts/plus-jakarta-sans").glob("*")
                            )
                        }
                        if stage in {"7.4c", "7.5", "7.6", "7.7-7.8", "7.10"}
                        else {},
                        "scope": "production SSR/protocol against owned local fixture API; no browser or database acceptance",
                        "coverage_ids_seen": len(reports),
                        "static_assets": static_assets,
                        "known_failure": "Next.js dynamic notFound emits RSC-only error view without JavaScript"
                        if known_failures
                        else None,
                        "known_failure_paths": known_failures,
                        "exit_code": 1 if known_failures else 0,
                        "cases": results,
                    },
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
            print(
                f"Completed {len(results)} production HTTP cases, 45 visible coverage reports and request-scope deduplication."
            )
            if known_failures:
                print(
                    f"FAILED: {len(known_failures)} dynamic 404 cases lack a visible server-rendered shell; see the retained report."
                )
                raise SystemExit(1)

    finally:
        if server is not None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait(timeout=5)
        api.shutdown()
        api.server_close()
        print(
            "Owned fixture API and production server stopped; development services untouched."
        )


if __name__ == "__main__":
    main()
