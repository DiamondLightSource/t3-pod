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
import tempfile
import threading
import warnings
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import cast

from .proxy import destination, resolve

NAME = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}"
REPO = r"[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9_.-]*"
PUBLIC = "all public repositories"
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
        http.client.HTTPSConnection("api.github.com", timeout=12)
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
    if opts.repo or opts.write or opts.default:
        raise ValueError("grant options require a session profile")
    if opts.status:
        print(keyring("status").strip() or "No named tokens saved.")
    elif opts.delete is not None:
        keyring("delete", opts.delete)
        print(f"Removed {opts.delete} locally. Revoke it separately on GitHub.")
    else:
        for profile in opts.add:
            add_profile(profile)


def grant_options(parser: argparse.ArgumentParser):
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("profile", nargs="?")
    action.add_argument(
        "--add", action="append", metavar="NAME", help="save or rotate a host PAT"
    )
    action.add_argument("--status", action="store_true", help="list host profile names")
    action.add_argument("--delete", metavar="NAME", help="delete a host keyring entry")
    action.add_argument(
        "--list", action="store_true", help="list active workspace grants"
    )
    action.add_argument("--remove", metavar="ALIAS", help="withdraw a workspace grant")
    action.add_argument("--clear", action="store_true")
    parser.add_argument(
        "--repo",
        action="append",
        metavar="OWNER/REPO",
        help="repeat to grant several repositories to one profile",
    )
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
    if not opts.repo or not all(re.fullmatch(REPO, name) for name in opts.repo):
        raise ValueError("specify --repo OWNER/REPO")
    if (alias == "default" or profile == "readonly") and opts.write:
        raise ValueError("default and readonly must be read-only")
    grant_access(
        path, profile, sorted({name.lower() for name in opts.repo}), opts.write
    )


def grant_access(path: Path, profile: str, repos: list[str] | None, write: bool):
    credential(profile)
    grant = {"profile": profile, "repos": repos, "write": write}
    scope = PUBLIC if repos is None else ", ".join(repos)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
        json.dump(grant, tmp)
    Path(tmp.name).replace(path)
    print(f"Granted {path.stem} for {scope} ({'write' if write else 'read'})")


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
        grant_access(state / cid / "default.json", "readonly", None, False)
    except (OSError, ValueError, subprocess.SubprocessError):
        print(
            "GitHub readonly profile unavailable. Starting without a grant.",
            file=sys.stderr,
        )
        return
    with tempfile.NamedTemporaryFile(dir=state, mode="w", delete=False) as tmp:
        tmp.write(repo)
    Path(tmp.name).replace(state / "readonly-repo")


def requested_repo(target: str) -> str:
    # The owner may itself be named "repos". Match Git service paths first.
    git = re.fullmatch(
        rf"({REPO})/(?:info/refs[?]service=)?git-(?:upload|receive)-pack", target
    )
    if git:
        return git[1].removesuffix(".git")
    api = re.match(rf"repos/({REPO})(?=/|[?]|$)", target)
    if not api:
        raise ValueError("Invalid repository")
    return api[1]


def require_public(
    conn: http.client.HTTPSConnection, repo: str, headers: dict[str, str]
):
    # Check visibility for each REST request, even with a broader host PAT.
    conn.request("GET", "/repos/" + repo, headers=headers)
    with conn.getresponse() as response:
        if response.status != 200:
            raise ValueError("Repository unavailable")
        metadata: dict[str, object] | None = json.load(response)
    if (
        not isinstance(metadata, dict)
        or metadata.get("visibility") != "public"
        or metadata.get("private") is not False
    ):
        raise ValueError("Repository is not public")
    if conn.sock is None:
        raise ValueError("GitHub connection closed")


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
        repo = requested_repo(target)
        public = grant["repos"] is None
        if not public and repo.lower() not in grant["repos"]:
            raise ValueError("Repository outside grant")
        host, path, service = route(
            self.command, target, repo, not public and grant["write"]
        )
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
        # Public Git transport needs no credentials or additional API access.
        if not (public and service):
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
            if public and not service:
                require_public(conn, repo, headers)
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
