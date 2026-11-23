#!/usr/bin/env python3
"""Own and verify the standalone HTTPS lab. Evidence contains case results only."""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from pathlib import Path
from threading import Barrier

from admin_lab_transport import ContainerTransport
from phase8a_evidence import LIVE_JOURNEYS, live_failures

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "docker-compose.admin-acceptance.yml"
API = "/api/v1/admin"
PREAUTH = "__Host-admin-preauth"
SESSION = "__Host-session"
PUBLIC_CLIENT = "https://public-client.example.test"
BOOTSTRAP = "/auth/csrf"

# Run inside an existing backend test image so no host crypto package is needed.
TLS_PROGRAM = """
import base64, hashlib, ipaddress, json
from datetime import UTC, datetime, timedelta
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
key = ec.generate_private_key(ec.SECP256R1())
public = key.public_key()
signer = ec.generate_private_key(ec.SECP256R1())
authority_key = signer.public_key()
now = datetime.now(UTC)
authority = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NaijaNews disposable lab CA")])
leaf = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NaijaNews isolated admin acceptance")])
bounds = {"start": now - timedelta(minutes=5), "end": now + timedelta(hours=12)}
ca = (x509.CertificateBuilder().subject_name(authority).issuer_name(authority)
    .public_key(authority_key)
    .serial_number(x509.random_serial_number())
    .not_valid_before(bounds["start"]).not_valid_after(bounds["end"])
    .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
    .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, None, None), True)
    .add_extension(x509.SubjectKeyIdentifier.from_public_key(authority_key), False)
    .sign(signer, hashes.SHA256()))
cert = (x509.CertificateBuilder().subject_name(leaf).issuer_name(authority)
    .public_key(public).serial_number(x509.random_serial_number())
    .not_valid_before(bounds["start"]).not_valid_after(bounds["end"])
    .add_extension(
        x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
    .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
    .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, None, None), True)
    .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(authority_key), False)
    .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
    .sign(signer, hashes.SHA256()))
print(json.dumps({
    "authority": ca.public_bytes(serialization.Encoding.PEM).decode(),
    "certificate": cert.public_bytes(serialization.Encoding.PEM).decode(),
    "private": key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()).decode(),
    "pin": base64.b64encode(hashlib.sha256(public.public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).digest()).decode(),
}))
"""


class ProofError(Exception):
    pass


def require(condition: object, detail: str) -> None:
    if not condition:
        raise ProofError(detail)


def executable(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise ProofError(f"Expected {name} on PATH")
    return path


class Result:
    def __init__(self, status: int, headers, body: bytes) -> None:
        self.status = status
        self.headers = {key.lower(): value for key, value in headers}
        self.cookies = [value for key, value in headers if key.lower() == "set-cookie"]
        self.body = body
        require(len(self.body) <= 1024 * 1024, "Unexpected oversized lab response")

    def data(self) -> dict:
        require(self.status == 200, f"Expected successful API data, got {self.status}")
        return json.loads(self.body)["data"]


class Client:
    def __init__(self, lab: Lab) -> None:
        self.lab = lab
        self.cookies: dict[str, str] = {}
        self.csrf: str | None = None

    def copy(self) -> Client:
        other = Client(self.lab)
        other.cookies = self.cookies.copy()
        other.csrf = self.csrf
        return other

    def call(self, path: str, *, method="GET", data=None, process="a", headers=None) -> Result:
        options = {"X-Phase8a-Process": process}
        if self.cookies:
            options["Cookie"] = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        if data is not None:
            options.update({"Origin": self.lab.origin, "Content-Type": "application/json"})
            if self.csrf:
                options["X-CSRF-Token"] = self.csrf
        options.update(headers or {})
        response = self.lab.request(API + path, method=method, data=data, headers=options)
        require(
            response.headers.get("x-phase8a-process") == f"api-{process}",
            "Expected the selected independent Flask process",
        )
        for raw in response.cookies:
            jar = SimpleCookie(raw)
            for name, item in jar.items():
                if item.value:
                    self.cookies[name] = item.value
                else:
                    self.cookies.pop(name, None)
        if response.status == 200:
            payload = response.data()
            if isinstance(payload, dict) and "csrf_token" in payload:
                self.csrf = payload["csrf_token"]
        return response

    def begin(self, user: dict) -> None:
        expect_status(self.call(BOOTSTRAP), 200)
        expect_status(
            self.call(
                "/auth/login",
                method="POST",
                data={"email": user["email"], "password": user["password"]},
            ),
            200,
        )
        require(
            PREAUTH in self.cookies and SESSION not in self.cookies, "Password issued authority"
        )


def expect_status(result: Result, expected: int) -> None:
    require(result.status == expected, f"Expected HTTP {expected}, received {result.status}")


def next_factor(user: dict) -> str:
    key = base64.b32decode(user["key"])
    deadline = time.monotonic() + 34
    while time.monotonic() < deadline:
        now = time.time()
        step = int(now) // 30
        counter = max(step - (0 if now % 30 < 3 else 1), user.get("last", -1) + 1)
        if counter <= step + 1 and now % 30 < 27:
            user["last"] = counter
            digest = hmac.digest(key, counter.to_bytes(8, "big"), "sha1")
            offset = digest[-1] & 15
            code = (int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF) % 1000000
            return f"{code:06d}"
        time.sleep(0.5)
    raise ProofError("No fresh TOTP counter before deadline")


def race(left, right) -> list[Result]:
    release = Barrier(2, timeout=10)

    def contender(call):
        release.wait()
        return call()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = [pool.submit(contender, action) for action in (left, right)]
        return [outcome.result() for outcome in outcomes]


def assert_winner(results: list[Result], rejected: set[int]) -> list[int]:
    statuses = [result.status for result in results]
    require(
        statuses.count(200) == 1 and any(value in rejected for value in statuses),
        f"Expected one race winner, received {statuses}",
    )
    return statuses


class Lab:
    def __init__(
        self, work: Path, backend_image: str, client_image: str | None, evidence_root: Path
    ) -> None:
        self.project = f"naijanews-admin-{secrets.token_hex(6)}"
        self.work = work
        self.output = evidence_root / self.project
        self.output.mkdir(parents=True, exist_ok=False)
        self.backend_image = backend_image
        self.frontend_image = f"naijanews-frontend:{self.project}"
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        self.origin = f"https://127.0.0.1:{self.port}"
        self.compose = [
            "compose",
            "--env-file",
            str(work / "compose.env"),
            "--project-directory",
            str(ROOT),
            "-f",
            str(COMPOSE),
            "-p",
            self.project,
            "--profile",
            "tools",
            "--profile",
            "delivery",
        ]
        self.report: dict[str, object] = {"project": self.project, "cases": {}}
        self.transport = (
            ContainerTransport(ROOT, work, self.project, client_image, self.command)
            if client_image
            else None
        )
        self.report["client"] = "isolated-linux-ingress-namespace" if client_image else "host"
        self.created = False
        self.image_built = False
        self.active_case = "startup"
        self.write_evidence()

    def write_evidence(self) -> None:
        (self.output / "evidence.json").write_text(
            json.dumps(self.report, indent=2) + "\n", encoding="utf-8"
        )

    def case(self, name: str, run) -> object:
        self.active_case = name
        print(f"Checking {name}", flush=True)
        try:
            result = run()
        except Exception as error:
            self.report["cases"][name] = {
                "status": "failed",
                "reason": str(error) if isinstance(error, ProofError) else type(error).__name__,
            }
            self.write_evidence()
            raise
        self.report["cases"][name] = {"status": "passed", "detail": result}
        self.write_evidence()
        return result

    def command(self, args, *, label, input_text=None, timeout=120):
        try:
            result = subprocess.run(  # noqa: S603 - fixed tools and argument lists
                [executable(args[0]), *args[1:]],
                cwd=ROOT,
                input=input_text,
                stdin=subprocess.DEVNULL if input_text is None else None,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise ProofError(f"{label} exceeded {timeout} seconds") from None
        require(result.returncode == 0, f"{label} exited {result.returncode}")
        return result.stdout

    def dc(self, *args, label=None, **kwargs):
        return self.command(["docker", *self.compose, *args], label=label or args[0], **kwargs)

    def request(self, path, *, method="GET", data=None, headers=None, tls=None):
        if self.transport:
            return Result(
                *self.transport.request(
                    authority=None if tls is not None else self.authority,
                    port=self.port,
                    method=method,
                    path=path,
                    headers=headers or {},
                    data=data,
                )
            )
        connection = http.client.HTTPSConnection(
            "127.0.0.1",
            self.port,
            timeout=22,
            context=tls or self.ssl_context,
        )
        try:
            body = json.dumps(data) if data is not None else None
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return Result(response.status, response.getheaders(), response.read(1024 * 1024 + 1))
        finally:
            connection.close()

    def ids(self):
        return self.command(
            ["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={self.project}"],
            label="list owned containers",
        ).split()

    def networks(self):
        return self.command(
            [
                "docker",
                "network",
                "ls",
                "-q",
                "--filter",
                f"label=com.docker.compose.project={self.project}",
            ],
            label="list owned networks",
        ).split()

    def driver(self, operation, payload=None):
        result = self.dc(
            "exec",
            "-T",
            "api-a",
            "python",
            "-m",
            "tests.phase8a_https",
            operation,
            input_text=json.dumps(payload) if payload else None,
            label=f"driver {operation}",
        )
        return json.loads(result.splitlines()[-1])

    def start(self):
        # Never run a fixture operation against a pre-existing project or host service.
        require(
            not self.ids() and not self.networks(), "The generated project already owns resources"
        )
        require(
            not any(name.startswith("ADMIN_LAB_") for name in os.environ),
            "Remove externally supplied ADMIN_LAB_* values before using the owned runner",
        )
        tls = json.loads(
            self.command(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--network",
                    "none",
                    "-i",
                    self.backend_image,
                    "python",
                    "-",
                ],
                input_text=TLS_PROGRAM,
                label="generate scoped TLS certificate",
            )
        )
        cert = self.work / "certificate.pem"
        cert.write_text(tls["certificate"], encoding="ascii")
        key = self.work / "private.pem"
        key.touch(mode=0o600)
        key.write_text(tls["private"], encoding="ascii")
        self.pin = tls["pin"]
        self.authority = tls["authority"]
        self.ssl_context = ssl.create_default_context(cadata=self.authority)
        env_path = self.work / "compose.env"
        env_path.touch(mode=0o600)
        env = {
            "PROJECT": self.project,
            "BACKEND": self.backend_image,
            "FRONTEND": self.frontend_image,
            "PORT": str(self.port),
            "TLS": self.work.as_posix(),
            "SECRET": secrets.token_hex(32),
            "KEYS": json.dumps(
                {"lab": base64.b64encode(secrets.token_bytes(32)).decode()},
                separators=(",", ":"),
            ),
            **{
                name: secrets.token_hex(24)
                for name in ("DB_PASSWORD", "RUNTIME_PASSWORD", "REDIS_PASSWORD")
            },
        }
        env_path.write_text(
            "".join(f"ADMIN_LAB_{name}='{value}'\n" for name, value in env.items()),
            encoding="utf-8",
        )

        config = json.loads(self.dc("config", "--format", "json"))
        self.validate_compose(config)
        digest = self.source_identity()
        self.report["frontend_source_sha256"] = digest
        self.report["git_revision"] = self.command(
            ["git", "rev-parse", "HEAD"], label="source revision"
        ).strip()
        print("Building the production frontend image", flush=True)
        self.command(
            [
                "docker",
                "build",
                "-f",
                "infra/refresh/Dockerfile.frontend",
                "--build-arg",
                f"REFRESH_SOURCE_SHA={digest}",
                "-t",
                self.frontend_image,
                "frontend",
            ],
            label="production frontend build",
            timeout=1200,
        )
        self.image_built = True
        self.created = True
        self.active_case = "start-owned-services"
        self.dc(
            "up",
            "-d",
            "--wait",
            "postgres",
            "redis",
            "ingress",
            timeout=150,
            label="start owned dependencies and ingress",
        )
        self.network_boundary({"postgres", "redis", "ingress"})
        self.active_case = "guarded-migration-and-bootstrap"
        raw = self.dc(
            "run", "--rm", "--no-deps", "-T", "prepare", label="guarded migration and bootstrap"
        )
        owner = json.loads(raw.splitlines()[-1])
        require(owner["migration"] == "c880001", "Expected the admin migration head")
        self.dc(
            "up", "-d", "api-a", "api-b", "frontend", label="start separate API processes and Next"
        )
        self.network_boundary({"postgres", "redis", "ingress", "api-a", "api-b", "frontend"})
        if self.transport:
            self.active_case = "linux-client"
            ingress = self.dc("ps", "-q", "ingress").strip()
            require(re.fullmatch(r"[0-9a-f]{12,64}", ingress), "Expected an owned ingress ID")
            self.transport.start(ingress)
        self.active_case = "https-readiness"
        self.wait_http()
        return owner

    def source_identity(self):
        digest = hashlib.sha256()
        sources = self.command(
            [
                "git",
                "ls-files",
                "-co",
                "--exclude-standard",
                "--",
                "frontend",
                "backend/app",
                "backend/tests/phase8a_https.py",
                "backend/tests/phase8a_worker.py",
                "infra/refresh/Dockerfile.frontend",
                "infra/nginx/admin-acceptance.conf",
                "docker-compose.admin-acceptance.yml",
                "infra/scripts/verify-admin-stack.py",
                "infra/scripts/admin_lab_transport.py",
                "infra/scripts/phase8a_evidence.py",
            ],
            label="source inventory",
        )
        for path in sorted(set(sources.splitlines())):
            item = ROOT / path
            if item.is_file():
                digest.update(path.encode() + b"\0" + hashlib.sha256(item.read_bytes()).digest())
        return digest.hexdigest()

    def validate_compose(self, config):
        services = config["services"]
        require(config["name"] == self.project, "Unexpected resolved project owner")
        require(
            bool(config["networks"]["default"]["internal"]), "Expected internal service network"
        )
        for name, service in services.items():
            ports = service.get("ports", [])
            if name == "ingress":
                require(
                    len(ports) == 1
                    and ports[0]["host_ip"] == "127.0.0.1"
                    and int(ports[0]["target"]) == self.port
                    and int(ports[0]["published"]) == self.port,
                    "Expected exactly one loopback TLS port",
                )
            else:
                require(
                    not ports and set(service["networks"]) == {"default"},
                    "A private service has an external endpoint",
                )
            require(
                all(
                    volume["type"] == "bind" and volume.get("read_only")
                    for volume in service.get("volumes", [])
                ),
                "Unexpected persistent or writable mount",
            )
        require(not config.get("volumes"), "The lab must not declare named volumes")

    def network_boundary(self, names):
        ids = self.ids()
        require(len(ids) == len(names), "Unexpected owned container count")
        raw = self.command(["docker", "inspect", *ids], label="verify owned network exposures")
        seen = set()
        for container in json.loads(raw):
            labels = container["Config"]["Labels"]
            name = labels["com.docker.compose.service"]
            seen.add(name)
            require(
                labels["com.docker.compose.project"] == self.project, "Unexpected container owner"
            )
            bindings = container["HostConfig"]["PortBindings"]
            networks = set(container["NetworkSettings"]["Networks"])
            expected = {f"{self.project}_default"}
            if name == "ingress":
                require(
                    bindings
                    == {f"{self.port}/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(self.port)}]},
                    "Unexpected live port binding",
                )
                expected.add(f"{self.project}_edge")
            else:
                require(not bindings, "A live private service publishes a port")
            require(networks == expected, "Unexpected live network attachment")
        require(seen == names, "Unexpected live service names")

    def wait_http(self):
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            try:
                if (
                    all(
                        self.request(
                            "/api/v1/health/ready", headers={"X-Phase8a-Process": item}
                        ).status
                        == 200
                        for item in ("a", "b")
                    )
                    and self.request("/admin/login").status == 200
                ):
                    return
            except ssl.SSLCertVerificationError as error:
                raise ProofError(
                    "Generated TLS authority did not verify the loopback leaf "
                    f"(verification code {error.verify_code})"
                ) from None
            except OSError:
                pass
            time.sleep(1)
        raise ProofError("Owned HTTPS stack did not become ready")

    def boundary(self):
        try:
            self.request("/admin/login", tls=ssl.create_default_context())
        except ssl.SSLCertVerificationError:
            pass
        else:
            raise ProofError("Untrusted certificate passed default TLS verification")
        protocols = {
            "/api/v1/health": 200,
            "/api/v1/categories": 200,
            "/api/v1/articles": 200,
            "/api/v1/admin/auth/me": 401,
            "/api/v1/admin/openapi.json": 404,
            "/admin": 307,
            "/admin/missing": 404,
            "/internal/revalidate": 403,
            "//internal/revalidate": 403,
            "/%69nternal/revalidate": 403,
            "/internal%2frevalidate": 403,
            "/%2569nternal/revalidate": 403,
        }
        for path, status in protocols.items():
            expect_status(self.request(path), status)
        denied_paths = (
            "/internal/revalidate",
            "/INTERNAL/revalidate",
            "//internal/revalidate",
            "/%69nternal/revalidate",
            "/internal%2frevalidate",
            "/internal%252frevalidate",
            "/admin/../internal/revalidate",
        )
        for method in ("GET", "HEAD", "OPTIONS", "POST"):
            for path in denied_paths:
                expect_status(self.request(path, method=method), 403)
        expect_status(self.request("/admin/login", headers={"Host": "wrong.example.test"}), 421)
        public = self.request("/api/v1/categories", headers={"Origin": PUBLIC_CLIENT})
        require(
            public.headers.get("access-control-allow-origin") == PUBLIC_CLIENT,
            "Public CORS origin regressed",
        )
        for method in ("GET", "HEAD", "OPTIONS"):
            result = self.request(
                API + BOOTSTRAP,
                method=method,
                headers={
                    "Origin": PUBLIC_CLIENT,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type,x-csrf-token",
                },
            )
            require(
                not any(key.startswith("access-control-") for key in result.headers),
                "Admin route emitted public CORS",
            )
            require(
                "no-store" in result.headers.get("cache-control", "")
                and "etag" not in result.headers
                and "age" not in result.headers,
                "Admin route emitted cached response metadata",
            )
        first = Client(self)
        expect_status(first.call(BOOTSTRAP), 200)
        otp = first.call(
            "/auth/login",
            method="POST",
            data={
                "email": "bad-proof@example.test",
                "password": secrets.token_urlsafe(20),
            },
            headers={"X-CSRF-Token": "invalid"},
        )
        expect_status(otp, 403)
        expect_status(
            first.call(
                "/auth/login",
                method="POST",
                data={
                    "email": "bad-proof@example.test",
                    "password": secrets.token_urlsafe(20),
                },
                headers={"Origin": PUBLIC_CLIENT},
            ),
            403,
        )
        return {
            "document_and_api_paths": len(protocols),
            "internal_denials": len(denied_paths) * 4,
            "isolated_tls_trust": True,
        }

    def browser(self, owner):
        lockout = self.driver("seed", {"name": "lockout-browser", "role": "viewer"})
        payload = {"origin": self.origin, "pin": self.pin, "owner": owner, "lockout": lockout}
        if self.transport:
            result = self.transport.browser(payload, lambda case: self.driver("age", case))
        else:
            result = subprocess.run(  # noqa: S603 - fixed local browser script
                [executable("node"), "frontend/scripts/verify-admin-https.mjs"],
                cwd=ROOT,
                capture_output=True,
                input=json.dumps({**payload, "compose": self.compose}) + "\n",
                encoding="utf-8",
                errors="replace",
                timeout=340,
                check=False,
            )
        lines = result.stdout.splitlines()
        require(lines, "Browser runner exited without a case report")
        outcome = json.loads(lines[-1])
        self.report["browser_cases"] = outcome.get("observations", [])
        require(
            result.returncode == 0
            and len(outcome["observations"]) == len(LIVE_JOURNEYS)
            and set(outcome["observations"]) == LIVE_JOURNEYS,
            f"Browser case failed: {outcome.get('failure', 'initialization')}"
            f" ({outcome.get('error', 'unknown')}, line {outcome.get('line', 'unknown')})"
            + (f": {outcome['fixture']}" if outcome.get("fixture") else ""),
        )
        return outcome["primary"]

    def authenticate(self, user, *, owner=False):
        client = Client(self)
        client.begin(user)
        expect_status(
            client.call(
                "/auth/totp",
                method="POST",
                data={"code": next_factor(user)},
                headers={
                    "X-Admin-Client-IP": "192.0.2.51",
                    "Forwarded": "for=192.0.2.51",
                    "X-Forwarded-For": "192.0.2.51",
                },
            ),
            200,
        )
        if owner:
            expect_status(
                client.call("/auth/step-up", method="POST", data={"code": next_factor(user)}), 200
            )
        return client

    def cross_process(self, owner):
        observations = {}
        user = self.driver("seed", {"name": "race-member", "role": "viewer"})
        candidate = Client(self)
        candidate.begin(user)
        candidate_b = candidate.copy()
        attempt = {"code": next_factor(user)}
        results = race(
            lambda: candidate.call("/auth/totp", method="POST", data=attempt),
            lambda: candidate_b.call("/auth/totp", method="POST", data=attempt, process="b"),
        )
        observations["totp"] = assert_winner(results, {401, 403})
        session = candidate if results[0].status == 200 else candidate_b
        expect_status(session.call("/auth/me", process="b"), 200)
        revoked = session.copy()
        expect_status(session.call("/auth/logout", method="POST", data={}), 200)
        expect_status(revoked.call("/auth/me", process="b"), 401)
        observations["revocation"] = [200, 401]

        left, right = Client(self), Client(self)
        for contender in (left, right):
            expect_status(contender.call(BOOTSTRAP), 200)
        attempt = {"email": user["email"], "password": user["password"], "code": user["recovery"]}
        observations["recovery"] = assert_winner(
            race(
                lambda: left.call("/auth/recovery", method="POST", data=attempt),
                lambda: right.call("/auth/recovery", method="POST", data=attempt, process="b"),
            ),
            {401, 403},
        )
        require(
            not any(SESSION in entry.cookies for entry in (left, right)),
            "Recovery granted a session",
        )

        invitation = owner.call(
            "/users/invites",
            method="POST",
            data={"email": "race-invite@example.test", "role": "viewer"},
        ).data()
        left, right = Client(self), Client(self)
        for contender in (left, right):
            expect_status(contender.call(BOOTSTRAP), 200)
        path = f"/invites/{invitation['token']}/accept"
        attempt = {"password": secrets.token_urlsafe(36)}
        observations["invite"] = assert_winner(
            race(
                lambda: left.call(path, method="POST", data=attempt),
                lambda: right.call(path, method="POST", data=attempt, process="b"),
            ),
            {401, 403},
        )
        require(
            not any(SESSION in entry.cookies for entry in (left, right)), "Invite granted a session"
        )

        second = self.driver("seed", {"name": "race-owner", "role": "owner"})
        other = self.authenticate(second, owner=True)
        owner_id = owner.call("/auth/me").data()["id"]
        other_id = other.call("/auth/me", process="b").data()["id"]
        disabled = {"active": False}
        observations["last_owner"] = assert_winner(
            race(
                lambda: owner.call(f"/users/{owner_id}", method="PATCH", data=disabled),
                lambda: other.call(
                    f"/users/{other_id}", method="PATCH", data=disabled, process="b"
                ),
            ),
            {409},
        )
        state = self.driver("state")
        require(state["owners"] == 1, "Expected one remaining usable owner")
        require(state["audit"].get("account.disabled") == 1, "Expected one committed deactivation")
        require(
            state["login_ips"]
            and all(
                ipaddress.ip_address(item) != ipaddress.ip_address("192.0.2.51")
                for item in state["login_ips"]
            ),
            "Ingress trusted a supplied peer header",
        )
        require(
            state["audit"].get("account.locked", 0),
            "Browser lockout did not create a durable audit event",
        )
        return observations

    def outage(self, user):
        client = self.authenticate(user)
        self.dc("pause", "redis", label="pause owned Redis")
        try:
            admin = client.call("/auth/me")
            expect_status(admin, 503)
            require(
                admin.headers.get("retry-after"),
                "Expected retry guidance while Redis is unavailable",
            )
            expect_status(self.request("/api/v1/categories"), 503)
        finally:
            self.dc("unpause", "redis", label="restore owned Redis")
        expect_status(client.call("/auth/me", process="b"), 200)

        def sql(statement):
            self.dc(
                "exec",
                "-T",
                "postgres",
                "psql",
                "-X",
                "-q",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                "lab_migrator",
                "-d",
                "phase8a_https",
                input_text=statement,
                label="inject or restore isolated runtime database outage",
            )

        sql(
            "ALTER ROLE lab_runtime NOLOGIN;\n"
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename='lab_runtime';\n"
        )
        try:
            expect_status(client.call("/auth/me"), 503)
            expect_status(client.call("/auth/logout", method="POST", data={}), 503)
            require(SESSION in client.cookies, "Failed logout falsely reported completion")
        finally:
            sql("ALTER ROLE lab_runtime LOGIN;\n")
        expect_status(client.call("/auth/me", process="b"), 200)
        return {
            "redis_and_database": "failed closed and recovered",
            "failed_logout_preserved_cookie": True,
        }

    def delivery(self):
        before = self.driver("state")
        require(
            before["notice"] == ["pending", 0]
            and before["broker_depth"] == 0
            and before["provider_deliveries"] == 0,
            "Expected durable intent without a queued task or worker",
        )
        self.dc("up", "-d", "worker", "beat", label="restore owned Celery delivery")
        deadline = time.monotonic() + 115
        while time.monotonic() < deadline:
            after = self.driver("state")
            if after["notice"] == ["sent", 2]:
                require(
                    after["provider_failures"] == 1 and after["provider_deliveries"] >= 1,
                    "Expected the fixture provider failure and recovery",
                )
                self.network_boundary(
                    {"postgres", "redis", "ingress", "api-a", "api-b", "frontend", "worker", "beat"}
                )
                return {
                    "lost_enqueue": True,
                    "recovered_by_beat": True,
                    "provider_failures": 1,
                    "attempts": 2,
                }
            time.sleep(2)
        raise ProofError("Worker did not recover the lost enqueue and provider failure")

    def close(self):
        if self.transport:
            self.transport.close()
        if self.created:
            # A failed paused-Redis fault can leave it suspended. Resume only this project.
            subprocess.run(  # noqa: S603 - fixed Docker command for the owned project
                [executable("docker"), *self.compose, "unpause", "redis"],
                cwd=ROOT,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=20,
                check=False,
            )
            self.dc("down", "--remove-orphans", label="remove owned stack", timeout=120)
        require(not self.ids() and not self.networks(), "Owned resources remain after cleanup")
        if self.image_built:
            self.command(
                ["docker", "image", "rm", self.frontend_image], label="remove owned image tag"
            )
        self.report["cleanup"] = {"containers": 0, "networks": 0}
        self.write_evidence()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend-image", default="naijanews-backend:dev")
    parser.add_argument(
        "--evidence-root", type=Path, default=ROOT / "backend/test-results/phase8a-https"
    )
    parser.add_argument(
        "--container-browser-image", help="Use a local pinned Linux Playwright image"
    )
    options = parser.parse_args()
    image_refs = (options.backend_image, options.container_browser_image)
    if any(
        ref and not re.fullmatch(r"[a-z0-9][a-zA-Z0-9._:/@-]{0,200}", ref) for ref in image_refs
    ):
        parser.error("Use a valid local Docker image reference")
    failure = False
    with tempfile.TemporaryDirectory(prefix="naijanews-admin-tls-") as directory:
        lab = Lab(
            Path(directory),
            options.backend_image,
            options.container_browser_image,
            options.evidence_root.resolve(),
        )
        try:
            owner = lab.start()
            lab.report["migration"] = owner["migration"]
            lab.case("https-network-cors-and-csrf", lab.boundary)
            lab.active_case = "real-chromium"
            print("Checking real browser account journeys", flush=True)
            primary = lab.browser(owner)
            lab.report["cases"]["real-chromium"] = {
                "status": "passed",
                "count": len(lab.report["browser_cases"]),
            }
            lab.write_evidence()
            lab.case("lost-enqueue-worker-and-provider-recovery", lab.delivery)
            owner_session = lab.authenticate(primary, owner=True)
            user = lab.driver("seed", {"name": "race-outage", "role": "viewer"})
            lab.case("redis-and-postgres-fail-closed", lambda: lab.outage(user))
            lab.case(
                "cross-process-consumption-and-revocation",
                lambda: lab.cross_process(owner_session),
            )
        except (Exception, KeyboardInterrupt) as error:
            failure = True
            reason = str(error) if isinstance(error, ProofError) else type(error).__name__
            lab.report["failed"] = {"case": lab.active_case, "reason": reason}
            lab.write_evidence()
            print(f"Failed {lab.active_case}: {reason}", flush=True)
        finally:
            try:
                lab.close()
            except (Exception, KeyboardInterrupt) as error:
                failure = True
                lab.report["cleanup"] = {"status": "failed", "reason": type(error).__name__}
                lab.write_evidence()
                print(f"Cleanup failed for {lab.project}", flush=True)
        if problems := live_failures(lab.report):
            failure = True
            lab.report["acceptance_failures"] = problems
            lab.write_evidence()
            for problem in problems:
                print(problem, flush=True)
        print(f"Evidence: {lab.output}", flush=True)
    raise SystemExit(1 if failure else 0)


if __name__ == "__main__":
    main()
