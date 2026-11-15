"""Stage 7.7 production cache/receiver proof using owned loopback HTTP fixtures.

Build frontend first. Run with backend's Python environment from the repository root.
No database, Redis, publisher network, live signer configuration or ingress is used.
Stage 7.9 still owns normal commit/dispatcher and external-denial acceptance.
"""

from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from datetime import UTC, datetime
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.revalidate import sign_revalidation
from flask import Flask


def main() -> None:
    frontend = ROOT / "frontend"
    fixture_file = frontend / "src/lib/fixtures/revalidation-python.json"
    protocol = json.loads(fixture_file.read_text(encoding="utf-8"))
    app = Flask("owned-refresh-proof")
    app.config["REVALIDATION_SECRET"] = protocol["secret"]
    # Recheck the committed fixture against the real Python signer, not a JS clone.
    import base64

    with app.app_context():
        for case in protocol["cases"]:
            packet = sign_revalidation(case["tags"], timestamp=int(case["timestamp"]))
            assert base64.b64encode(packet.body).decode() == case["body_base64"]
            assert packet.signature == case["signature"]
    loader = """
const fs = require('node:fs'), ts = require('typescript');
const source = fs.readFileSync('src/lib/api/fixtures.test-support.ts', 'utf8');
const output = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText;
const m = {exports:{}}; new Function('module','exports',output)(m,m.exports);
process.stdout.write(JSON.stringify(m.exports));
"""
    fixtures = json.loads(subprocess.check_output(["node", "-e", loader], cwd=frontend))
    guard = Lock()
    calls: list[str] = []
    state = {"title": "Before refresh", "expiring_failed": False}
    category = fixtures["category"]
    categories = [
        category,
        {**category, "id": 3, "slug": "expiring", "name": "Expiring"},
    ]
    page_meta = {"has_more": False, "next_cursor": None}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args: object) -> None:
            pass

        def do_GET(self) -> None:
            with guard:
                calls.append(self.path)
            path = urlsplit(self.path)
            query = parse_qs(path.query)
            expiring = query.get("category") == ["expiring"]
            seconds = 3 if expiring else 60
            status = 200
            cached = False
            if path.path == "/api/v1/categories":
                body = {"data": categories, "meta": page_meta}
            elif path.path == "/api/v1/tags/oyo":
                body = {"data": fixtures["tag"], "meta": {}}
            elif path.path == "/api/v1/articles":
                cached = True
                if expiring and state["expiring_failed"]:
                    status = 503
                    body = {
                        "status": 503,
                        "code": "service_unavailable",
                        "title": "Fixture outage",
                    }
                else:
                    body = {
                        "data": [{**fixtures["article"], "title": state["title"]}],
                        "meta": {
                            **page_meta,
                            "updates_version": "fixture-displayed-baseline",
                        },
                    }
            elif path.path == "/api/v1/stories":
                # Keep unrelated ranked reads uncached to isolate article proof.
                body = {"data": [fixtures["story"]], "meta": page_meta}
            else:
                status = 404
                body = {"status": 404, "code": "not_found", "title": "Fixture missing"}
            encoded = json.dumps(body).encode()
            self.send_response(status)
            self.send_header(
                "Content-Type",
                "application/json" if status == 200 else "application/problem+json",
            )
            self.send_header("Content-Length", str(len(encoded)))
            if cached and status == 200:
                self.send_header(
                    "Cache-Control", f"public, max-age={seconds}, must-revalidate"
                )
                self.send_header("Age", "0")
                self.send_header(
                    "Expires", formatdate(time.time() + seconds, usegmt=True)
                )
            else:
                self.send_header("Cache-Control", "no-store")
            if status == 503:
                self.send_header("Retry-After", "5")
            self.end_headers()
            self.wfile.write(encoded)

    api = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=api.serve_forever, daemon=True).start()
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    env = {
        **os.environ,
        "API_INTERNAL_URL": f"http://127.0.0.1:{api.server_port}",
        "SITE_URL": "https://refresh.fixture.example",
        "REVALIDATION_SECRET": protocol["secret"],
        "NODE_ENV": "production",
    }
    log_path = ROOT / "backend/test-results/phase7-refresh-production.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, object]] = []
    server = None

    def http(
        path: str,
        *,
        method: str = "GET",
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, str]:
        request = Request(
            f"http://127.0.0.1:{port}{path}",
            method=method,
            data=body,
            headers=headers or {},
        )
        try:
            response = urlopen(request, timeout=20)
        except HTTPError as error:
            response = error
        with response:
            content = response.read().decode()
            if method == "GET" and not path.startswith("/internal"):
                assert "no-store" in response.headers.get("Cache-Control", "")
            return response.status, content

    def count(
        category_slug: str | None = None,
        tag_slug: str | None = None,
        cursor: str | None = None,
    ) -> int:
        with guard:
            return sum(
                urlsplit(path).path == "/api/v1/articles"
                and parse_qs(urlsplit(path).query).get("category", [None])[0]
                == category_slug
                and parse_qs(urlsplit(path).query).get("tag", [None])[0] == tag_slug
                and parse_qs(urlsplit(path).query).get("cursor", [None])[0] == cursor
                for path in calls
            )

    def record(name: str) -> None:
        results.append(
            {"name": name, "passed": True, "at_utc": datetime.now(UTC).isoformat()}
        )

    def signed(tags: list[str]) -> tuple[bytes, dict[str, str]]:
        with app.app_context():
            packet = sign_revalidation(tags)
        return packet.body, {
            "Content-Type": "application/json",
            "X-Revalidation-Timestamp": packet.timestamp,
            "X-Revalidation-Signature": packet.signature,
        }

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
                cwd=frontend,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            for _ in range(80):
                if server.poll() is not None:
                    raise RuntimeError(f"Owned Next process exited; inspect {log_path}")
                try:
                    if http("/internal/revalidate")[0] == 405:
                        break
                except (OSError, URLError):
                    time.sleep(0.25)
            else:
                raise RuntimeError("Owned Next process did not become ready")
            record("unsupported method rejected by production route")
            for path in ["/categories/politics", "/tags/oyo"]:
                status, html = http(path)
                assert status == 200 and "Before refresh" in html
                assert (
                    "Refresh headlines" in html and "fixture-displayed-baseline" in html
                )
                http(path)
            assert count("politics") == count(tag_slug="oyo") == 1
            record(
                "real Next data cache reuses first-page envelopes; discovery remains uncached"
            )
            with guard:
                assert (
                    sum(urlsplit(path).path == "/api/v1/categories" for path in calls)
                    >= 4
                )
            state["title"] = "After signed refresh"
            body, headers = signed(["category:politics"])
            bad_headers = {**headers, "X-Revalidation-Signature": "sha256=" + "0" * 64}
            assert (
                http(
                    "/internal/revalidate",
                    method="POST",
                    body=body,
                    headers=bad_headers,
                )[0]
                == 401
            )
            assert "Before refresh" in http("/categories/politics")[1]
            assert count("politics") == 1
            record("bad signature causes no invalidation")
            assert (
                http("/internal/revalidate", method="POST", body=body, headers=headers)[
                    0
                ]
                == 204
            )
            assert "After signed refresh" in http("/categories/politics")[1]
            assert "Before refresh" in http("/tags/oyo")[1]
            assert count("politics") == 2 and count(tag_slug="oyo") == 1
            record(
                "Python-signed category expiration blocks for fresh affected data and retains unrelated cache"
            )
            assert (
                http("/internal/revalidate", method="POST", body=body, headers=headers)[
                    0
                ]
                == 204
            )
            assert "After signed refresh" in http("/categories/politics")[1]
            record("duplicate delivery safely re-invalidates")
            body, headers = signed(["articles"])
            assert (
                http("/internal/revalidate", method="POST", body=body, headers=headers)[
                    0
                ]
                == 204
            )
            assert "After signed refresh" in http("/tags/oyo")[1]
            record("global articles scope expires all news dependencies")
            for _ in range(2):
                assert http("/categories/politics?cursor=owned-continuation")[0] == 200
            assert count("politics", cursor="owned-continuation") == 2
            record(
                "continuations always reach origin; native first-page refresh destination omits cursors"
            )
            body, headers = signed(["articles", "story:5"])
            tampered = body.replace(b"story:5", b"global ")
            assert (
                http(
                    "/internal/revalidate",
                    method="POST",
                    body=tampered,
                    headers=headers,
                )[0]
                == 401
            )
            record("production raw-body tampering rejected")
            # Use a separate scope so cache lifetime can be tested without long sleeps.
            assert "After signed refresh" in http("/categories/expiring")[1]
            state["expiring_failed"] = True
            time.sleep(3.1)
            status, html = http("/categories/expiring")
            assert status == 200 and "temporarily unavailable" in html
            # The ranked fixture has a different headline; old article text must vanish.
            assert "After signed refresh" not in html
            record("expired framework envelope is never rendered during origin outage")
            # No real configured secret should appear in served browser chunks.
            for directory in [frontend / ".next/static"]:
                assert all(
                    protocol["secret"]
                    not in source.read_text(encoding="utf-8", errors="ignore")
                    for source in directory.rglob("*.js")
                )
            record("receiver secret is absent from browser JavaScript")
        print(
            f"Passed {len(results)} production cache/receiver cases; Python fixtures match real signer."
        )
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
        sources = (
            [Path(__file__), fixture_file, frontend / "next.config.ts"]
            + list((frontend / "src").rglob("*.ts"))
            + list((frontend / "src").rglob("*.tsx"))
        )
        output = ROOT / "docs/evidence/phase7/stage7.7-7.8/cache-receiver.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(
                {
                    "recorded_at_utc": datetime.now(UTC).isoformat(),
                    "base_commit": subprocess.check_output(
                        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
                    ).strip(),
                    "scope": "production Next cache and Python-signed HTTP receiver only; no commit dispatcher, browser, database, ingress or activation acceptance",
                    "cases": results,
                    "expected_cases": 10,
                    "all_passed": len(results) == 10,
                    "source_sha256_utf8_lf": {
                        path.relative_to(ROOT).as_posix(): hashlib.sha256(
                            path.read_text(encoding="utf-8-sig").encode()
                        ).hexdigest()
                        for path in sorted(set(sources))
                    },
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(
            "Owned processes stopped; development data and sender configuration unchanged."
        )


if __name__ == "__main__":
    main()
