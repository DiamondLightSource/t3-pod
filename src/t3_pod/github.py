"""Session-scoped GitHub grants. Only the host reads the desktop keyring."""

import argparse
import base64
import contextlib
import fcntl
import getpass
import http.client
import json
import re
import subprocess
import sys
import warnings
from pathlib import Path
from typing import TYPE_CHECKING, cast
from urllib.parse import unquote

from . import settings
from .forge import (
    NAME,
    Broker,
    InvalidBodyError,
    Upstream,
    git_route,
)
from .forge import active_profiles as active_profiles
from .tls import tls_context

if TYPE_CHECKING:
    from .runtime import Workspace

REPO = r"[A-Za-z0-9-]+/[A-Za-z0-9_-][A-Za-z0-9_.-]*"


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


# Keep consent and secret in one atomic keyring value. Legacy bare PATs
# and replacements from other tools are always broker-only.
SHARED = "t3-pod:shared:"
FINE_GRAINED = r"github_pat_[a-zA-Z0-9_]+"


def valid_pat(profile: str, token: str) -> bool:
    return bool(
        re.fullmatch(FINE_GRAINED, token)
        or (profile == "readonly" and re.fullmatch(r"ghp_[a-zA-Z0-9]+", token))
    )


def credential(profile: str, *, shared: bool = False) -> str:
    value = keyring("get", profile)
    if profile == "readonly" and value.startswith(SHARED):
        value = value.removeprefix(SHARED)
    elif shared:
        raise ValueError("Token sharing disabled")
    if not valid_pat(profile, value):
        raise ValueError("No valid GitHub PAT available")
    return value


def confirm_sharing(token: str, scopes: str | None) -> bool:
    print(
        "Use a short-lived public read-only PAT. Sharing lets every process in "
        "every pod with a readonly grant, including isolated projects, copy the "
        "raw PAT and use all its permissions directly, including private reads "
        "or writes outside broker rules."
    )
    if not token.startswith("ghp_") or scopes is None:
        print(
            "Warning: cannot verify permissions. Check GitHub settings before sharing."
        )
    elif scopes.strip():
        print(
            "Warning: this classic PAT has additional scopes. Even public_repo "
            "allows writes. Check GitHub settings before sharing."
        )
    else:
        print("Classic PAT has no scopes (public read access).")
    answer = input("Share this PAT globally with T3 and agents? [y/N] ")
    return answer.strip().lower() in ("y", "yes")


def add_profile(profile: str):
    if not re.fullmatch(NAME, profile):
        raise ValueError("invalid profile")
    if not sys.stdin.isatty():
        raise ValueError("Run --add in an interactive terminal")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            kind = "GitHub" if profile == "readonly" else "Fine-grained GitHub"
            token = getpass.getpass(f"{kind} PAT for {profile}: ").strip()
        except getpass.GetPassWarning:
            raise ValueError("Could not disable terminal echo") from None
    if not valid_pat(profile, token):
        if profile == "readonly":
            raise ValueError("Expected a classic or fine-grained GitHub PAT")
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
            response = conn.getresponse()
        except http.client.HTTPException:
            raise ValueError("Could not validate GitHub PAT") from None
        if response.status != 200:
            raise ValueError(f"GitHub returned HTTP {response.status}. Nothing saved.")
        scopes = response.getheader("X-OAuth-Scopes")
    if profile == "readonly" and confirm_sharing(token, scopes):
        token = SHARED + token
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
        help="grant saved profiles now and remember them for this project",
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
    action.add_argument(
        "--remove", metavar="NAME", help="revoke a grant and forget it for this project"
    )
    action.add_argument(
        "--clear",
        action="store_true",
        help="withdraw all grants and forget project profiles",
    )


def grant(folder: Path, profiles: list[str]):
    for profile in profiles:
        credential(profile)
    for profile in profiles:
        (folder / (profile + ".grant")).touch(mode=0o600)
        print(f"Granted {profile}")


def manage(workspace: "Workspace", cid: str, opts: argparse.Namespace):
    folder = workspace.state / cid
    if not folder.is_dir():
        raise ValueError("Restart the session with GitHub broker support")
    if opts.list:
        print("\n".join(active_profiles(folder)) or "No active profiles.")
        return
    with (workspace.state / "options.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if opts.clear or opts.remove is not None:
            # Revocation must work even if the saved options are unreadable.
            names = active_profiles(folder) if opts.clear else [opts.remove]
            for name in names:
                if not re.fullmatch(NAME, name):
                    raise ValueError("invalid profile")
                (folder / (name + ".grant")).unlink(missing_ok=True)
        record = settings.load(workspace)
        if not record:
            raise ValueError("Restart the session to restore its launch options")
        own = settings.LaunchOptions(**record["options"])
        if opts.clear or opts.remove is not None:
            own.gh_auth = (
                []
                if opts.clear
                else [name for name in own.gh_auth if name != opts.remove]
            )
        else:
            grant(folder, opts.profiles)
            own.gh_auth = list(dict.fromkeys([*own.gh_auth, *opts.profiles]))
        settings.save(workspace, own, record["approved"])


def proposed(options: settings.LaunchOptions, automatic: bool, yes: bool) -> list[str]:
    """Confirm this session's grants independently of persistent launch approval."""
    if options.no_gh_auth:
        return []
    grants: list[str] = []
    if automatic:
        with contextlib.suppress(OSError, ValueError, subprocess.SubprocessError):
            if "readonly" in keyring("status").splitlines():
                grants.append("readonly")
                print("GitHub access: readonly (automatic)")
    names = [name for name in options.gh_auth if name != "readonly"]
    if not names:
        return grants
    print("Additional GitHub access for t3-pod")
    for name in names:
        if not re.fullmatch(NAME, name):
            raise ValueError("invalid GitHub profile name")
        sources: list[str] = []
        if name in options.global_profiles:
            sources.append("global default")
        if name in (options.own or options).gh_auth:
            sources.append("project")
        print(f"  {name} ({', '.join(sources)})")
    if yes:
        return grants + names
    if not sys.stdin.isatty():
        print("Skipping additional GitHub grants without a terminal or --yes.")
        return grants
    answer = input("Grant these additional profiles to this session? [Y/n] ")
    return grants + names if answer.lower() in ("", "y", "yes") else grants


CREATE = r"issues|pulls|issues/[1-9][0-9]*/comments"


def route(method: str, target: str, write: bool) -> tuple[str, str, str]:
    """Restrict the broker protocol and destinations. GitHub authorizes repos."""
    git = git_route(method, target, write, "github.com", REPO)
    if git:
        return git
    path, _, query = target.partition("?")
    if (
        method == "GET"
        and re.fullmatch(
            rf"repos/{REPO}(?:/"
            r"(?:issues(?:/[1-9][0-9]*(?:/comments)?)?"
            r"|pulls(?:/[1-9][0-9]*(?:/(?:comments|reviews))?)?"
            r"|actions/runs(?:/[1-9][0-9]*(?:/jobs)?)?"
            r"|releases(?:/(?:latest|[1-9][0-9]*|tags/[A-Za-z0-9_-][A-Za-z0-9_.-]*))?"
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
            rf"repos/{REPO}/(?:{CREATE}"
            r"|pulls/[1-9][0-9]*/(?:reviews|comments(?:/[1-9][0-9]*/replies)?)"
            r"|actions/(?:runs/[1-9][0-9]*/rerun(?:-failed-jobs)?|jobs/[1-9][0-9]*/rerun)"
            r"|releases)",
            target,
        )
    ):
        return "api.github.com", "/" + target, ""
    if (
        write
        and method == "PATCH"
        and re.fullmatch(rf"repos/{REPO}/(?:issues|pulls)/[1-9][0-9]*", target)
    ):
        return "api.github.com", "/" + target, ""
    if (
        write
        and method == "PUT"
        and re.fullmatch(rf"repos/{REPO}/pulls/[1-9][0-9]*/merge", target)
    ):
        return "api.github.com", "/" + target, ""
    raise ValueError("Unsupported GitHub request")


def validated_body(method: str, path: str, body: bytes) -> bytes:
    """Accept only the supported fields for each operation."""
    if method == "PUT" and len(body) > 512:
        raise ValueError("Oversized merge request")
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError("Expected fields")
    fields = cast(dict[str, object], data)
    if not all(isinstance(value, str) for value in fields.values()):
        raise ValueError("Expected string values")
    if method == "POST":
        fields = post_fields(path, fields)
    elif method == "PATCH":
        if not fields:
            raise ValueError("Missing edit fields")
        state = fields.get("state", "open")
        if fields.keys() - {"title", "body", "state"} or state not in (
            "open",
            "closed",
        ):
            raise ValueError("Invalid issue or pull request edit")
    else:
        sha = fields.get("sha")
        if (
            fields.keys() - {"sha", "merge_method"}
            or not isinstance(sha, str)
            or not re.fullmatch("[0-9a-f]{40}", sha)
            or fields.get("merge_method", "merge") not in ("merge", "squash", "rebase")
        ):
            raise ValueError("Invalid merge request")
    return json.dumps(fields).encode()


def post_fields(path: str, fields: dict[str, object]) -> dict[str, object]:
    """Translate the client's string fields to GitHub JSON types."""
    if path.endswith(("/rerun", "/rerun-failed-jobs")):
        if fields:
            raise ValueError("Reruns take no fields")
    elif path.endswith("/releases"):
        flags = {"draft", "prerelease", "generate_release_notes"}
        if not fields.get("tag_name") or fields.keys() - flags - {
            "name",
            "body",
            "tag_name",
            "target_commitish",
        }:
            raise ValueError("Invalid release fields")
        for key in flags & fields.keys():
            if fields[key] not in ("true", "false"):
                raise ValueError("Expected true or false")
            fields[key] = fields[key] == "true"
    elif path.endswith("/replies"):
        if fields.keys() != {"body"} or not fields["body"]:
            raise ValueError("Missing reply")
    else:
        commit = fields.get("commit_id")
        if not isinstance(commit, str) or not re.fullmatch("[0-9a-f]{40}", commit):
            raise ValueError("Expected reviewed commit")
        if path.endswith("/reviews"):
            event = fields.get("event")
            if (
                fields.keys() - {"commit_id", "event", "body"}
                or event not in ("APPROVE", "REQUEST_CHANGES", "COMMENT")
                or (event != "APPROVE" and not fields.get("body"))
            ):
                raise ValueError("Invalid review")
        else:
            line = fields.get("line")
            if (
                fields.keys() - {"commit_id", "path", "line", "side", "body"}
                or not fields.get("path")
                or not fields.get("body")
                or fields.get("side", "RIGHT") not in ("LEFT", "RIGHT")
                or not isinstance(line, str)
                or not re.fullmatch("[1-9][0-9]{0,8}", line)
            ):
                raise ValueError("Invalid review comment")
            fields["line"] = int(line)
    return fields


# Only these fixed operations can reach GraphQL. The client supplies variables.
THREADS = """query($owner:String!,$repo:String!,$number:Int!,$after:String){
  repository(owner:$owner,name:$repo){pullRequest(number:$number){
    reviewThreads(first:50,after:$after){pageInfo{hasNextPage endCursor}
      nodes{id isResolved path line comments(first:1){nodes{url body}}}}}}}"""
RESOLVE = """mutation($id:ID!){
  resolveReviewThread(input:{threadId:$id}){thread{id isResolved}}}"""


def graphql(query: str, **variables: object) -> Upstream:
    payload = json.dumps({"query": query, "variables": variables}).encode()
    return Upstream("POST", "api.github.com", "/graphql", payload)


class GitHub(Broker):
    def shared_readonly(self) -> str:
        if not self.policy.check("api.github.com:443"):
            raise ValueError
        token = credential("readonly", shared=True)
        # The keyring may have blocked while the grant or policy changed.
        if not self.policy.check("api.github.com:443"):
            raise ValueError
        return token

    def authorization(self, alias: str, git: bool) -> str:
        token = credential(alias)
        if git:
            return (
                "Basic "
                + base64.b64encode(("x-access-token:" + token).encode()).decode()
            )
        return "Bearer " + token

    def prepare(self, method: str, target: str, write: bool, body: bytes) -> Upstream:
        if method == "GET" and (
            match := re.fullmatch(
                rf"repos/({REPO})/pulls/([1-9][0-9]{{0,9}})/threads"
                r"(?:[?]after=([A-Za-z0-9_+=/%-]+))?",
                target,
            )
        ):
            cursor = unquote(match[3]) if match[3] else None
            if cursor and not re.fullmatch(r"[A-Za-z0-9_+=/-]+", cursor):
                raise ValueError("Invalid review thread cursor")
            owner, repo = match[1].split("/")
            return graphql(
                THREADS, owner=owner, repo=repo, number=int(match[2]), after=cursor
            )
        if (
            write
            and method == "POST"
            and (
                match := re.fullmatch(
                    r"review-threads/([A-Za-z0-9_-]+)/resolve", target
                )
            )
        ):
            if body not in (b"", b"{}"):
                raise InvalidBodyError
            return graphql(RESOLVE, id=match[1])
        host, path, service = route(method, target, write)
        if method in ("PUT", "PATCH") or (
            method == "POST"
            and not service
            and not re.fullmatch(rf"/repos/{REPO}/(?:{CREATE})", path)
        ):
            try:
                body = validated_body(method, path, body)
            except ValueError as error:
                raise InvalidBodyError from error
        return Upstream(method, host, path, None if method == "GET" else body, service)
