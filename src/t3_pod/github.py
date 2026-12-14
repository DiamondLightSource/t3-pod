"""Session-scoped GitHub grants. Only the host reads the desktop keyring."""

import argparse
import base64
import contextlib
import http.client
import json
import re
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import cast

from .proxy import destination, resolve

NAME = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}"
REPO = r"[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9_.-]*"
LIMIT = 32 * 1024 * 1024


def credential(profile: str) -> str:
    result = subprocess.run(
        [Path.home() / ".local/bin/gh-auth", "--credential", profile, "get"],
        input="protocol=https\nhost=github.com\n\n",
        cwd="/",
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    match = re.search(r"^password=(github_pat_[a-zA-Z0-9_]+)$", result.stdout, re.M)
    if not match:
        raise ValueError("No fine-grained token available")
    return match[1]


def grant_options(parser: argparse.ArgumentParser):
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("profile", nargs="?")
    action.add_argument("--list", action="store_true")
    action.add_argument("--remove", metavar="ALIAS")
    action.add_argument("--clear", action="store_true")
    parser.add_argument("--repo", metavar="OWNER/REPO")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--default", action="store_true", help="read-only default")


def manage(state: Path, cid: str, opts: argparse.Namespace):
    folder = state / cid
    if not folder.is_dir():
        raise ValueError("Restart the session with GitHub broker support")
    if not opts.profile and (opts.repo or opts.write or opts.default):
        raise ValueError("grant options require a profile")
    if opts.list or opts.clear:
        for path in sorted(folder.glob("*.json")):
            if opts.clear:
                path.unlink()
            else:
                print(path.stem, path.read_text())
        return
    profile = opts.profile or opts.remove
    if not profile or not re.fullmatch(NAME, profile):
        raise ValueError("invalid profile")
    alias = "default" if opts.default else profile
    path = folder / (alias + ".json")
    if opts.remove:
        path.unlink(missing_ok=True)
        return
    if not opts.repo or not re.fullmatch(REPO, opts.repo):
        raise ValueError("specify --repo OWNER/REPO")
    if alias == "default" and opts.write:
        raise ValueError("default must be read-only")
    grant_access(path, profile, opts.repo, opts.write)


def grant_access(path: Path, profile: str, repo: str, write: bool):
    credential(profile)
    grant = {"profile": profile, "repo": repo, "write": write}
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
        json.dump(grant, tmp)
    Path(tmp.name).replace(path)
    print(f"Granted {path.stem} for {repo} ({'write' if write else 'read'})")


def origin_repo(project: Path) -> str | None:
    # Read only the literal local origin, ignoring includes and URL rewrites.
    config = project / ".git" / "config"
    if config.parent.is_symlink() or config.is_symlink() or not config.is_file():
        return None
    try:
        raw = subprocess.check_output(
            [
                "/usr/bin/git",
                "config",
                "--no-includes",
                "--file",
                str(config),
                "--null",
                "--get-all",
                "remote.origin.url",
            ],
            cwd="/",
            stderr=subprocess.DEVNULL,
            timeout=3,
        ).decode("ascii")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    match = re.fullmatch(
        rf"(?:https://github[.]com/|git@github[.]com:|ssh://git@github[.]com/)({REPO})/?\x00",
        raw,
        re.ASCII | re.I,
    )
    return match[1].removesuffix(".git") if match else None


def launch_repo(project: Path, state: Path, unattended: bool) -> str | None:
    repo = origin_repo(project)
    if repo and unattended:
        # A previous agent could have edited the writable Git configuration.
        pin = state / "readonly-repo"
        if not pin.is_file() or pin.read_text() != repo:
            print("Skipping GitHub access. Launch interactively to confirm the origin.")
            return None
    return repo


def grant_readonly(state: Path, cid: str, repo: str):
    try:
        grant_access(state / cid / "default.json", "readonly", repo, False)
    except (OSError, ValueError, subprocess.SubprocessError):
        print(
            "GitHub readonly profile unavailable. Starting without a grant.",
            file=sys.stderr,
        )
        return
    with tempfile.NamedTemporaryFile(dir=state, mode="w", delete=False) as tmp:
        tmp.write(repo)
    Path(tmp.name).replace(state / "readonly-repo")


def route(method: str, target: str, repo: str, write: bool) -> tuple[str, str, str]:
    """Return fixed upstream host, path and optional Git service."""
    git = re.fullmatch(
        re.escape(repo)
        + r"(?:\.git)?/(info/refs\?service=)?(git-upload-pack|git-receive-pack)",
        target,
        re.I,
    )
    if git:
        service = git[2].lower()
        if (service == "git-upload-pack" or write) and method == (
            "GET" if git[1] else "POST"
        ):
            prefix = "info/refs?service=" if git[1] else ""
            return "github.com", f"/{repo}.git/{prefix}{service}", service
    base = "repos/" + repo
    path, _, query = target.partition("?")
    if path.lower().startswith(base.lower()) and re.fullmatch(
        r"[a-zA-Z0-9_=&%+.,-]*", query
    ):
        suffix = path[len(base) :]
        if (
            method == "GET"
            and re.fullmatch(
                r"(?:/(?:issues|pulls)(?:/[1-9][0-9]*(?:/comments)?)?)?", suffix
            )
        ) or (
            write
            and method == "POST"
            and not query
            and re.fullmatch(r"/(?:issues|pulls|issues/[1-9][0-9]*/comments)", suffix)
        ):
            return "api.github.com", "/" + target, ""
    raise ValueError("Outside grant")


class GitHub(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path: Path, folder: Path, allowed: set[str] | None):
        self.slots = threading.BoundedSemaphore(4)
        self.folder = folder
        self.allowed = allowed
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
        except (ValueError, FileNotFoundError, KeyError):
            self.send_error(403)
        except (OSError, http.client.HTTPException, subprocess.SubprocessError):
            self.send_error(502)
        finally:
            server.slots.release()

    do_POST = do_GET  # noqa: N815

    def forward(self, server: GitHub):
        alias, _, target = self.path[1:].partition("/")
        if not re.fullmatch(NAME, alias) or self.headers.get("Transfer-Encoding"):
            raise ValueError
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 <= size <= LIMIT or (self.command == "GET" and size):
            raise ValueError
        body = self.rfile.read(size)
        if len(body) != size:
            raise ValueError
        grant = json.loads((server.folder / (alias + ".json")).read_text())
        host, path, service = route(self.command, target, grant["repo"], grant["write"])
        if not destination(host + ":443", server.allowed):
            raise ValueError
        address = resolve(host)
        if not address:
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
        token = credential(grant["profile"])
        auth = base64.b64encode(("x-access-token:" + token).encode()).decode()
        headers["Authorization"] = "Basic " + auth if service else "Bearer " + token
        # Pin the checked IP, verify the original DNS name. No redirects or
        # caller-controlled upstream headers, even on errors.
        with (
            socket.create_connection(address, timeout=30) as raw,
            contextlib.closing(http.client.HTTPSConnection(host, timeout=30)) as conn,
        ):
            conn.sock = ssl.create_default_context().wrap_socket(
                raw, server_hostname=host
            )
            conn.request(
                self.command, path, body if self.command == "POST" else None, headers
            )
            with conn.getresponse() as response:
                if not 200 <= response.status < 300:
                    self.send_error(response.status if response.status >= 400 else 502)
                    return
                self.send_response(response.status)
                self.send_header(
                    "Content-Type",
                    response.getheader("Content-Type") or "application/octet-stream",
                )
                self.end_headers()
                while chunk := response.read(65536):
                    self.wfile.write(chunk)
