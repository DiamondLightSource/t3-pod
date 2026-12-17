"""Shared Git and API transport for host-authorized forge requests."""

import contextlib
import getpass
import http.client
import json
import re
import socket
import socketserver
import ssl
import subprocess
import sys
import threading
import warnings
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import NamedTuple, cast

from .proxy import Policy, resolve
from .terminal import ask, question
from .tls import tls_context

NAME = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}"
LIMIT = 32 * 1024 * 1024


def keyring(
    action: str, profile: str = "", token: str = "", *, gitlab: str | None = None
) -> str:
    # Use the host GI bindings even when the launcher runs from a uv tool venv.
    if action != "status" and not re.fullmatch(NAME, profile):
        raise ValueError("invalid profile")
    result = subprocess.run(
        [
            "/usr/bin/python3",
            "-I",
            Path(__file__).with_name("_keyring.py"),
            action,
            profile,
            *([gitlab] if gitlab is not None else []),
        ],
        input=token,
        cwd="/",
        capture_output=True,
        text=True,
        timeout=15,
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "Keyring unavailable")
    return result.stdout


def require_terminal():
    if not sys.stdin.isatty():
        raise ValueError("Run --add in an interactive terminal")


def confirm_replace(profile: str, where: str = ""):
    require_terminal()
    answer = ask(
        f"{profile} is already saved{where}. Replace its token? "
        "This affects every session using it. [y/N] "
    )
    if answer.strip().lower() not in ("y", "yes"):
        raise ValueError(f"{profile} not replaced. Nothing changed.")


def prompt_token(profile: str, label: str) -> str:
    if not re.fullmatch(NAME, profile):
        raise ValueError("invalid profile")
    require_terminal()
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(
                question(f"{label} for {profile}: ", secret=True)
            ).strip()
        except getpass.GetPassWarning:
            raise ValueError("Could not disable terminal echo") from None


class Grant(NamedTuple):
    name: str
    host: str = ""
    pin: str = ""


class InvalidBodyError(ValueError):
    """A permitted route received invalid fields."""


class RefusedError(ValueError):
    """A refusal whose reason is safe to show inside the pod."""


class Upstream(NamedTuple):
    method: str
    host: str
    path: str
    body: bytes | None
    service: str = ""


def git_route(
    method: str, target: str, write: bool, host: str, repo_pattern: str
) -> tuple[str, str, str] | None:
    git = re.fullmatch(
        rf"({repo_pattern})/(info/refs[?]service=)?(git-upload-pack|git-receive-pack)",
        target,
    )
    if git:
        repo = git[1].removesuffix(".git")
        service = git[3]
        if (service == "git-upload-pack" or write) and method == (
            "GET" if git[2] else "POST"
        ):
            prefix = "info/refs?service=" if git[2] else ""
            return host, f"/{repo}.git/{prefix}{service}", service
    return None


def active_profiles(folder: Path) -> list[str]:
    return sorted(path.stem for path in folder.glob("*.grant"))


class Broker(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path: Path, folder: Path, policy: Policy):
        self.slots = threading.BoundedSemaphore(4)
        self.folder = folder
        self.policy = policy
        super().__init__(str(path), Request)

    def profiles(self) -> list[str]:
        return active_profiles(self.folder)

    def grant(self, alias: str, target: str) -> Grant:
        if not (self.folder / (alias + ".grant")).is_file():
            raise ValueError("Inactive profile")
        return Grant(alias)

    @contextlib.contextmanager
    def track(self, grant: Grant, raw: socket.socket):
        yield

    def address(self, host: str, grant: Grant) -> tuple[str, int] | None:
        return resolve(host)

    def check_grant(self, grant: Grant):
        """Recheck session-specific restrictions before dialing."""

    def prepare(self, method: str, target: str, grant: Grant, body: bytes) -> Upstream:
        raise NotImplementedError

    def shared_readonly(self) -> str:
        raise ValueError

    def authorization(self, grant: Grant, git: bool) -> str:
        raise NotImplementedError


class Request(BaseHTTPRequestHandler):
    timeout = 20

    def log_message(self, format: str, *args: object):
        pass

    def do_GET(self):  # noqa: N802
        server = cast(Broker, self.server)
        if not server.slots.acquire(blocking=False):
            self.send_error(503)
            return
        try:
            self.forward(server)
        except ssl.SSLError:
            # Certificate failures are also ValueErrors. Don't report a refusal.
            self.diagnostic(
                502,
                "Cannot verify server certificate. Check the host's CA certificates.",
            )
        except RefusedError as error:
            self.diagnostic(403, str(error))
        except (ValueError, FileNotFoundError, KeyError):
            self.send_error(403)
        except (OSError, http.client.HTTPException, subprocess.SubprocessError):
            self.send_error(502)
        finally:
            server.slots.release()

    do_POST = do_GET  # noqa: N815
    do_PATCH = do_GET  # noqa: N815
    do_PUT = do_GET  # noqa: N815

    def diagnostic(self, status: int, message: str):
        # Git displays plain-text errors from the HTTP transport.
        self.send_response(status, message)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write((message + "\n").encode())

    def forward(self, server: Broker):
        # A page in T3's preview browser can send requests to loopback. Browsers
        # mark most of them, but not GETs to names like [::ffff:127.0.0.1]. Git
        # and the API clients use 127.0.0.1 and never send these headers.
        if (
            "Origin" in self.headers
            or "Sec-Fetch-Site" in self.headers
            or not self.headers.get("Host", "").startswith("127.0.0.1:")
        ):
            raise ValueError
        alias, _, target = self.path[1:].partition("/")
        if not re.fullmatch(NAME, alias):
            raise ValueError
        if "Transfer-Encoding" in self.headers:
            self.diagnostic(
                411, "Chunked uploads unsupported. Keep pushes below 32 MiB."
            )
            return
        size = int(self.headers.get("Content-Length", "0"))
        if size > LIMIT:
            self.diagnostic(413, "Broker request exceeds the 32 MiB limit.")
            return
        if size < 0 or (self.command == "GET" and size):
            raise ValueError
        body = self.rfile.read(size)
        if len(body) != size:
            raise ValueError
        if self.path == "/profiles" and self.command == "GET":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(server.profiles()).encode())
            return
        grant = server.grant(alias, target)
        if self.path == "/readonly/token" and self.command == "GET":
            token = server.shared_readonly()
            server.grant(alias, target)  # Recheck after the keyring lookup.
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(token.encode())
            return
        try:
            upstream = server.prepare(self.command, target, grant, body)
        except (InvalidBodyError, RecursionError):
            self.send_error(400)
            return
        host, service = upstream.host, upstream.service
        if not server.policy.check(host + ":443"):
            raise ValueError
        address = server.address(host, grant)
        if not address or not server.policy.check(host + ":443"):
            raise ValueError
        headers = {"User-Agent": "t3-pod"}
        if service:
            if self.headers.get("Git-Protocol") == "version=2":
                headers["Git-Protocol"] = "version=2"
            if self.command == "POST":
                headers["Content-Type"] = f"application/x-{service}-request"
                if self.headers.get("Content-Encoding") == "gzip":
                    headers["Content-Encoding"] = "gzip"
        else:
            headers["Content-Type"] = "application/json"
        try:
            headers["Authorization"] = server.authorization(grant, bool(service))
        except (ValueError, OSError, subprocess.SubprocessError):
            self.diagnostic(503, "Check the host keyring and saved profile.")
            return
        if not server.policy.check(host + ":443"):
            raise ValueError
        server.check_grant(grant)
        # Pin the checked IP, verify the original DNS name. No redirects or
        # caller-controlled upstream headers, even on errors.
        with (
            socket.create_connection(address, timeout=30) as raw,
            server.policy.track(host, raw),
            server.track(grant, raw),
            contextlib.closing(http.client.HTTPSConnection(host, timeout=30)) as conn,
        ):
            conn.sock = tls_context().wrap_socket(raw, server_hostname=host)
            conn.request(upstream.method, upstream.path, upstream.body, headers)
            with conn.getresponse() as response:
                # A 401 would make Git prompt for credentials inside the pod.
                if response.status == 401:
                    self.diagnostic(403, "Check the saved profile on the host.")
                    return
                if not 200 <= response.status < 300:
                    self.send_error(response.status if response.status >= 400 else 502)
                    return
                self.send_response(response.status)
                self.send_header(
                    "Content-Type",
                    response.getheader("Content-Type") or "application/octet-stream",
                )
                self.end_headers()
                # Headers are committed. A withdrawn or interrupted stream
                # must end here, without appending an HTTP error to its body.
                try:
                    while chunk := response.read(65536):
                        self.wfile.write(chunk)
                except (OSError, http.client.HTTPException):
                    self.close_connection = True
