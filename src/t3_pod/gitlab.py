"""Session-only GitLab grants for restricted REST and smart HTTPS."""

import argparse
import base64
import contextlib
import ipaddress
import re
import socket
import threading
from pathlib import Path

from . import control, proxy, relay
from .forge import (
    NAME,
    Broker,
    Grant,
    RefusedError,
    Upstream,
    confirm_replace,
    git_route,
    keyring,
    prompt_token,
)
from .proxy import Policy, destination

PART = r"[A-Za-z0-9_][A-Za-z0-9_.-]*"
PROJECT = rf"(?:[1-9][0-9]*|{PART}(?:%2[Ff]{PART})+)"
# Project details can include a reusable runner registration token.
API = rf"projects/{PROJECT}/(?:issues|merge_requests|pipelines)(?:/[1-9][0-9]*)?"
PRIVATE = tuple(
    map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
)


def options(parser: argparse.ArgumentParser):
    parser.add_argument("--host", default="gitlab.com", type=str.lower)
    pins = parser.add_mutually_exclusive_group()
    pins.add_argument(
        "--internal",
        action="store_true",
        help="look up the host's private IPv4 address and pin it for this grant",
    )
    pins.add_argument("--internal-ip", help="pin a private IPv4 address for this grant")
    actions = parser.add_mutually_exclusive_group(required=True)
    for action in ("add", "delete", "grant", "remove"):
        actions.add_argument("--" + action, metavar="NAME")
    actions.add_argument("--list", action="store_true", help="show all active grants")
    actions.add_argument(
        "--saved", action="store_true", help="list names for this host"
    )


def validate(host: str, name: str, pin: str = ""):
    if not host.isascii() or destination(host + ":443", None) != host:
        raise ValueError("Expected an exact GitLab DNS name")
    if not re.fullmatch(NAME, name):
        raise ValueError("Invalid profile")
    if pin and not any(ipaddress.IPv4Address(pin) in net for net in PRIVATE):
        raise ValueError("Expected an RFC 1918 address")


def lookup(host: str) -> str:
    """The one private address to pin for a host, from this host's DNS."""
    try:
        answers = sorted(set(proxy.ipv4_answers(host, 443)))
    except socket.gaierror:
        raise ValueError(f"Cannot resolve {host} to an IPv4 address") from None
    found = ", ".join(answers)
    if all(proxy.permitted(ip, []) for ip in answers):
        raise ValueError(
            f"{host} has a public address ({found}). Grant without --internal."
        )
    if len(answers) != 1:
        raise ValueError(f"{host} has more than one IPv4 address ({found})")
    try:
        validate(host, "readonly", found)
    except ValueError as error:
        raise ValueError(f"{host} resolves to {found}. {error}") from None
    return found


def pat(token: str) -> str:
    if not re.fullmatch(r"glpat-[A-Za-z0-9_.-]+", token):
        raise ValueError("Expected a GitLab glpat- token")
    return token


def manage_profiles(opts: argparse.Namespace) -> bool:
    host = opts.host
    validate(host, "readonly")
    if opts.saved:
        print(keyring("status", gitlab=host).strip() or "No saved profiles.")
    elif opts.add is not None:
        if opts.add in keyring("status", gitlab=host).splitlines():
            confirm_replace(opts.add, f" for {host}")
        token = pat(prompt_token(opts.add, f"GitLab PAT for {host}"))
        keyring("put", opts.add, token, gitlab=host)
        print(f"Saved {opts.add} for {host}.")
    elif opts.delete is not None:
        keyring("delete", opts.delete, gitlab=host)
        print("Deleted locally. Revoke the token separately on GitLab.")
    else:
        return False
    return True


def manage(folder: Path, opts: argparse.Namespace):
    args = ["list"]
    if not opts.list:
        name = opts.grant if opts.grant is not None else opts.remove
        pin = opts.internal_ip or ""
        validate(opts.host, name, pin)
        if opts.internal:
            pin = lookup(opts.host)
        if opts.grant:
            pat(keyring("get", name, gitlab=opts.host))
        args = ["grant" if opts.grant else "remove", opts.host, name, pin]
    active = control.command(folder, "gitlab", args)
    if opts.internal:
        print(f"Pinned {opts.host} to {args[-1]}.")
    print("\n".join(sorted(active or ())) or "No active GitLab grants.")


class GitLab(Broker):
    def __init__(self, path: Path, folder: Path, policy: Policy):
        self.lock = threading.Lock()
        self.grants: dict[tuple[str, str], Grant] = {}
        self.active: dict[socket.socket, Grant] = {}
        super().__init__(path, folder, policy)

    def profiles(self) -> list[str]:
        with self.lock:
            return sorted(f"{host} {name}" for host, name in self.grants)

    def update(self, args: list[str]) -> set[str]:
        with self.lock:
            if args != ["list"]:
                action, host, name, pin = args
                validate(host, name, pin)
                if action not in ("grant", "remove"):
                    raise ValueError("Unknown GitLab action")
                old = self.grants.pop((host, name), None)
                for sock, grant in self.active.items():
                    if grant is old:
                        with contextlib.suppress(OSError):
                            sock.shutdown(socket.SHUT_RDWR)
                if action == "grant":
                    self.grants[host, name] = Grant(name, host, pin)
            return {f"{g.host} {g.name} {g.pin}".rstrip() for g in self.grants.values()}

    def server_close(self):
        with self.lock:
            self.grants.clear()
            for sock in self.active:
                with contextlib.suppress(OSError):
                    sock.shutdown(socket.SHUT_RDWR)
        super().server_close()

    def grant(self, alias: str, target: str) -> Grant:
        host = target.partition("/")[0]
        with self.lock:
            return self.grants[host, alias]

    @contextlib.contextmanager
    def track(self, grant: Grant, raw: socket.socket):
        with raw.dup() as handle:
            with self.lock:
                if self.grants.get((grant.host, grant.name)) is not grant:
                    raise ValueError("Grant withdrawn")
                self.active[handle] = grant
            try:
                yield
            finally:
                with self.lock:
                    del self.active[handle]

    def address(self, host: str, grant: Grant) -> tuple[str, int] | None:
        if not grant.pin:
            return super().address(host, grant)
        # Only this broker may cross a private network route. Reject mixed
        # DNS answers and individual host or broadcast routes in any table.
        if host != grant.host:
            return None
        if set(proxy.ipv4_answers(host, 443)) != {grant.pin}:
            raise RefusedError(
                "GitLab address does not match the grant. Grant again on the host."
            )
        if ipaddress.IPv4Network(grant.pin) in proxy.routes():
            return None
        return grant.pin, 443

    def check_grant(self, grant: Grant):
        with self.lock:
            if self.grants.get((grant.host, grant.name)) is not grant:
                raise ValueError("Grant withdrawn")
        if grant.pin and ipaddress.IPv4Network(grant.pin) in relay.own_addresses():
            raise ValueError("Refusing this host's own address")

    def authorization(self, grant: Grant, git: bool) -> str:
        token = pat(keyring("get", grant.name, gitlab=grant.host))
        if git:
            return "Basic " + base64.b64encode(("oauth2:" + token).encode()).decode()
        return "Bearer " + token

    def prepare(self, method: str, target: str, grant: Grant, body: bytes) -> Upstream:
        host, _, path = target.partition("/")
        if host != grant.host:
            raise ValueError
        if method == "GET" and path.startswith("api/") and re.fullmatch(API, path[4:]):
            return Upstream(method, host, "/api/v4/" + path[4:], None)
        if path.startswith("git/") and not path.lower().startswith("git/api/"):
            route = git_route(
                method, path[4:], grant.name != "readonly", host, rf"{PART}(?:/{PART})+"
            )
            if route:
                _, endpoint, service = route
                return Upstream(
                    method, host, endpoint, body if method == "POST" else None, service
                )
        raise ValueError("Unsupported GitLab route")
