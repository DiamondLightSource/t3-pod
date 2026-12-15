"""Session-scoped GitHub grants. Only the host reads the desktop keyring."""

import argparse
import base64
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
from typing import cast

from .proxy import Policy, resolve
from .tls import tls_context

NAME = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}"
REPO = r"[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9_.-]*"
LIMIT = 32 * 1024 * 1024


def keyring(action: str, profile: str = "", token: str = "") -> str:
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


def credential(profile: str) -> str:
    token = keyring("get", profile)
    if not re.fullmatch(r"github_pat_[a-zA-Z0-9_]+", token):
        raise ValueError("No fine-grained token available")
    return token


def add_profile(profile: str):
    if not re.fullmatch(NAME, profile):
        raise ValueError("invalid profile")
    if not sys.stdin.isatty():
        raise ValueError("Run --add in an interactive terminal")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            token = getpass.getpass(f"Fine-grained GitHub PAT for {profile}: ").strip()
        except getpass.GetPassWarning:
            raise ValueError("Could not disable terminal echo") from None
    if not re.fullmatch(r"github_pat_[a-zA-Z0-9_]+", token):
        raise ValueError("Expected a fine-grained GitHub PAT")
    with contextlib.closing(
        http.client.HTTPSConnection("api.github.com", timeout=12, context=tls_context())
    ) as conn:
        try:
            conn.request(
                "GET",
                "/user",
                headers={"Authorization": "Bearer " + token, "User-Agent": "t3-pod"},
            )
            status = conn.getresponse().status
        except http.client.HTTPException:
            raise ValueError("Could not validate GitHub PAT") from None
        if status != 200:
            raise ValueError(f"GitHub returned HTTP {status}. Nothing saved.")
    keyring("put", profile, token)
    print(f"Saved {profile} in the desktop keyring.")


def manage_profiles(opts: argparse.Namespace):
    if opts.saved:
        print(keyring("status").strip() or "No named tokens saved.")
    elif opts.delete is not None:
        keyring("delete", opts.delete)
        print(f"Removed {opts.delete} locally. Revoke it separately on GitHub.")
    else:
        for profile in opts.add:
            add_profile(profile)


def grant_options(parser: argparse.ArgumentParser):
    parser.add_argument(
        "profiles",
        nargs="*",
        metavar="NAME",
        help="grant these saved profiles to the running workspace",
    )
    parser.add_argument(
        "--grant",
        action="store_true",
        help="grant the named or --add profiles to the running workspace",
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--add", action="append", metavar="NAME", help="save or rotate a host PAT"
    )
    action.add_argument(
        "--saved",
        action="store_true",
        help="list saved token names in the host keyring",
    )
    action.add_argument("--delete", metavar="NAME", help="delete a host keyring entry")
    action.add_argument(
        "--list", action="store_true", help="list active workspace grants"
    )
    action.add_argument("--remove", metavar="NAME", help="withdraw a workspace grant")
    action.add_argument(
        "--clear",
        action="store_true",
        help="withdraw all grants from the running workspace",
    )


def active_profiles(folder: Path) -> list[str]:
    return sorted(path.stem for path in folder.glob("*.grant"))


def grant(folder: Path, profiles: list[str]):
    for profile in profiles:
        credential(profile)
    for profile in profiles:
        (folder / (profile + ".grant")).touch(mode=0o600)
        print(f"Granted {profile}")


def manage(state: Path, cid: str, opts: argparse.Namespace):
    folder = state / cid
    if not folder.is_dir():
        raise ValueError("Restart the session with GitHub broker support")
    if opts.list:
        print("\n".join(active_profiles(folder)) or "No active profiles.")
    elif opts.clear or opts.remove is not None:
        names = active_profiles(folder) if opts.clear else [opts.remove]
        for name in names:
            if not re.fullmatch(NAME, name):
                raise ValueError("invalid profile")
            (folder / (name + ".grant")).unlink(missing_ok=True)
    else:
        grant(folder, opts.profiles)


def grant_readonly(state: Path, cid: str):
    try:
        grant(state / cid, ["readonly"])
    except (OSError, ValueError, subprocess.SubprocessError):
        print(
            "GitHub readonly profile unavailable. Starting without a grant.",
            file=sys.stderr,
        )


def route(method: str, target: str, write: bool) -> tuple[str, str, str]:
    """Restrict the broker protocol and destinations. GitHub authorizes repos."""
    git = re.fullmatch(
        rf"({REPO})/(info/refs[?]service=)?(git-upload-pack|git-receive-pack)", target
    )
    if git:
        repo = git[1].removesuffix(".git")
        service = git[3]
        if (service == "git-upload-pack" or write) and method == (
            "GET" if git[2] else "POST"
        ):
            prefix = "info/refs?service=" if git[2] else ""
            return "github.com", f"/{repo}.git/{prefix}{service}", service
    path, _, query = target.partition("?")
    if (
        method == "GET"
        and re.fullmatch(
            rf"repos/{REPO}(?:/"
            r"(?:issues(?:/[1-9][0-9]*(?:/comments)?)?"
            r"|pulls(?:/[1-9][0-9]*(?:/(?:comments|reviews))?)?"
            r"|commits/[0-9a-f]{40}/(?:check-runs|status)))?",
            path,
        )
        and re.fullmatch(r"[a-zA-Z0-9_=&%+.,-]*", query)
    ):
        return "api.github.com", "/" + target, ""
    if (
        write
        and method == "POST"
        and re.fullmatch(
            rf"repos/{REPO}/(?:issues|pulls|issues/[1-9][0-9]*/comments)", target
        )
    ):
        return "api.github.com", "/" + target, ""
    raise ValueError("Unsupported GitHub request")


class GitHub(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path: Path, folder: Path, policy: Policy):
        self.slots = threading.BoundedSemaphore(4)
        self.folder = folder
        self.policy = policy
        super().__init__(str(path), Request)


class Request(BaseHTTPRequestHandler):
    timeout = 20

    def log_message(self, format: str, *args: object):
        pass

    def do_GET(self):  # noqa: N802
        server = cast(GitHub, self.server)
        if not server.slots.acquire(blocking=False):
            self.send_error(503)
            return
        try:
            self.forward(server)
        except ssl.SSLError:
            # Certificate failures are also ValueErrors. Don't report a refusal.
            self.diagnostic(
                502,
                "Cannot verify GitHub's certificate. Check the host's CA certificates.",
            )
        except (ValueError, FileNotFoundError, KeyError):
            self.send_error(403)
        except (OSError, http.client.HTTPException, subprocess.SubprocessError):
            self.send_error(502)
        finally:
            server.slots.release()

    do_POST = do_GET  # noqa: N815

    def diagnostic(self, status: int, message: str):
        # Git displays plain-text errors from the HTTP transport.
        self.send_response(status, message)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write((message + "\n").encode())

    def forward(self, server: GitHub):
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
            self.diagnostic(413, "GitHub request exceeds the 32 MiB limit.")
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
            self.wfile.write(json.dumps(active_profiles(server.folder)).encode())
            return
        if not (server.folder / (alias + ".grant")).is_file():
            raise ValueError("Inactive profile")
        host, path, service = route(self.command, target, alias != "readonly")
        if not server.policy.check(host + ":443"):
            raise ValueError
        address = resolve(host)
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
            token = credential(alias)
        except (ValueError, OSError, subprocess.SubprocessError):
            self.diagnostic(503, "Check the host keyring and saved GitHub profile.")
            return
        auth = base64.b64encode(("x-access-token:" + token).encode()).decode()
        headers["Authorization"] = "Basic " + auth if service else "Bearer " + token
        if not server.policy.check(host + ":443"):
            raise ValueError
        # Pin the checked IP, verify the original DNS name. No redirects or
        # caller-controlled upstream headers, even on errors.
        with (
            socket.create_connection(address, timeout=30) as raw,
            server.policy.track(host, raw),
            contextlib.closing(http.client.HTTPSConnection(host, timeout=30)) as conn,
        ):
            conn.sock = tls_context().wrap_socket(raw, server_hostname=host)
            conn.request(
                self.command, path, body if self.command == "POST" else None, headers
            )
            with conn.getresponse() as response:
                # A 401 would make Git prompt for credentials inside the pod.
                if response.status == 401:
                    self.diagnostic(403, "Check the saved GitHub profile on the host.")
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
