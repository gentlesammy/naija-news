"""Optional Linux client for the owned admin lab's loopback namespace."""

from __future__ import annotations

import base64
import json
import shutil
import ssl
import subprocess
from pathlib import Path
from threading import Timer

NODE_HTTPS = r"""
const https = require("node:https");
const fs = require("node:fs");
const tls = require("node:tls");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
const send = (result) => console.log(JSON.stringify(result));
const request = https.request({
  host: "127.0.0.1",
  port: input.port,
  method: input.method,
  path: input.path,
  headers: input.headers,
  ca: input.authority || undefined,
  rejectUnauthorized: true,
  // The HTTP Host rejection case changes the header, not the TLS peer identity.
  checkServerIdentity: (_name, cert) => tls.checkServerIdentity("127.0.0.1", cert),
}, (response) => {
  const body = [];
  let size = 0;
  response.on("data", (chunk) => {
    size += chunk.length;
    if (size > 1024 * 1024) request.destroy(new Error("response too large"));
    else body.push(chunk);
  });
  response.once("end", () => {
    const headers = [];
    for (let i = 0; i < response.rawHeaders.length; i += 2) {
      headers.push([response.rawHeaders[i], response.rawHeaders[i + 1]]);
    }
    send({ status: response.statusCode, headers, body: Buffer.concat(body).toString("base64") });
  });
});
request.setTimeout(22000, () => request.destroy(new Error("timeout")));
request.on("error", (error) => send({
  certificateError: [
    "UNABLE_TO_VERIFY_LEAF_SIGNATURE", "UNABLE_TO_GET_ISSUER_CERT_LOCALLY",
    "DEPTH_ZERO_SELF_SIGNED_CERT", "CERT_HAS_EXPIRED", "ERR_TLS_CERT_ALTNAME_INVALID",
    "SELF_SIGNED_CERT_IN_CHAIN", "CERT_NOT_YET_VALID",
  ].includes(error.code),
  failed: true,
}));
request.end(input.data === null ? undefined : JSON.stringify(input.data));
"""


class ContainerTransport:
    """Keep TLS and Chromium inside the Docker-owned nginx network namespace."""

    def __init__(self, root: Path, work: Path, name: str, image: str, command) -> None:
        self.root = root
        self.work = work / "client"
        self.name = f"{name}-client"
        self.image = image
        self.command = command
        self.started = False

    def start(self, ingress: str) -> None:
        self.work.mkdir()
        modules = self.root / "frontend/node_modules"
        version = json.loads((modules / "playwright/package.json").read_text(encoding="utf-8"))[
            "version"
        ]
        packages = self.work / "node_modules"
        packages.mkdir()
        for module in ("playwright", "playwright-core"):
            source = modules / ".pnpm" / f"{module}@{version}" / "node_modules" / module
            shutil.copytree(source, packages / module)
        shutil.copyfile(
            self.root / "frontend/scripts/verify-admin-https.mjs",
            self.work / "verify-admin-https.mjs",
        )
        self.command(
            [
                "docker",
                "run",
                "--pull",
                "never",
                "--detach",
                "--rm",
                "--name",
                self.name,
                "--network",
                f"container:{ingress}",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges",
                "--log-driver",
                "none",
                "--shm-size",
                "192m",
                "--memory",
                "1024m",
                "--mount",
                f"type=bind,source={self.work.as_posix()},target=/lab,readonly",
                self.image,
                "sleep",
                "1800",
            ],
            label="start scoped Linux TLS and Chromium client",
        )
        self.started = True

    def request(self, *, authority, port, method, path, headers, data):
        result = json.loads(
            self.command(
                ["docker", "exec", "-i", self.name, "node", "-e", NODE_HTTPS],
                label="Linux HTTPS request",
                input_text=json.dumps(
                    {
                        "authority": authority,
                        "port": port,
                        "method": method,
                        "path": path,
                        "data": data,
                        "headers": headers,
                    }
                ),
                timeout=32,
            )
        )
        if result.get("certificateError"):
            error = ssl.SSLCertVerificationError("Linux TLS verification rejected the peer")
            error.verify_code = 20
            raise error
        if result.get("failed"):
            raise OSError("Linux loopback TLS request failed")
        return result["status"], result["headers"], base64.b64decode(result["body"])

    def browser(self, payload, age):
        docker = shutil.which("docker")
        if docker is None:
            raise RuntimeError("Docker is unavailable")
        command = [docker, "exec", "-i", "-w", "/lab", self.name, "node", "verify-admin-https.mjs"]
        # The pipes carry private browser proofs. Only the final result is returned to the runner.
        with subprocess.Popen(  # noqa: S603 - fixed browser command in the owned container
            command,
            cwd=self.root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
        ) as process:
            if process.stdin is None or process.stdout is None:
                raise RuntimeError("Browser control pipes are unavailable")
            timer = Timer(340, process.kill)
            timer.start()
            result = ""
            try:
                process.stdin.write(json.dumps({**payload, "control": True}) + "\n")
                process.stdin.flush()
                for line in process.stdout:
                    message = json.loads(line)
                    deadline = message.get("deadline")
                    if deadline not in {"step-up", "idle"}:
                        result = line
                        break
                    print(f"Applying synthetic browser {deadline} deadline", flush=True)
                    try:
                        reply = age({"deadline": deadline, "bearer": message["bearer"]})
                    except Exception as error:
                        reply = {"aged": False, "error": type(error).__name__}
                    process.stdin.write(json.dumps(reply) + "\n")
                    process.stdin.flush()
                process.stdin.close()
                return subprocess.CompletedProcess(command, process.wait(timeout=15), stdout=result)
            finally:
                timer.cancel()
                if process.poll() is None:
                    process.kill()

    def close(self) -> None:
        if self.started:
            self.command(["docker", "stop", self.name], label="remove owned Linux client")
            self.started = False
