"""Transparent TCP from the workspace to approved addresses.

The container has loopback only. For each grant the host adds the approved
addresses to the container's loopback, with a NAT redirect from them to one
listener that the host creates in the container's network namespace and keeps.
The host reads each connection's original destination, checks it against the
current grants and connects. Nothing in the container can add or widen a
grant: it has no network capabilities and no grant socket.
"""

import contextlib
import ipaddress
import json
import os
import re
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from .control import address
from .endpoint import Endpoint
from .engine import RELAYS

LOCAL = "127.0.0.1"
# Container APIs, T3 and the two broker listeners.
RESERVED = {2375, 2376, 3773, *(port for port, _ in RELAYS)}

SO_ORIGINAL_DST = 80
# Grants stay inside private, shared and documentation ranges: never public,
# loopback, link-local, multicast or reserved. The HTTPS broker serves public
# hosts.
PRIVATE = [
    ipaddress.IPv4Network(n)
    for n in (
        "10.0.0.0/8",
        "100.64.0.0/10",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.0.2.0/24",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "198.51.100.0/24",
        "203.0.113.0/24",
    )
]
# Connections and their handler threads in progress at once.
LIMIT = 64
# Seconds a device may keep replying after the workspace's side ends.
LINGER = 30
# Seconds to reuse the host's own addresses before reading them again.
OWN_TTL = 2
LABEL = "[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
MARK = "# t3-pod tcp grant"
# The host's ip and nft, in the container's network namespace through
# Podman's own user namespace.
SBIN = os.pathsep.join([os.environ.get("PATH", ""), "/usr/sbin", "/sbin"])


@dataclass(frozen=True)
class Grant:
    text: str
    name: str | None
    networks: tuple[ipaddress.IPv4Network, ...]
    ports: tuple[int, ...]
    local: bool = False

    def permits(self, ip: str, port: int) -> bool:
        addr = ipaddress.IPv4Address(ip)
        return any(addr in n for n in self.networks) and (
            not self.ports or port in self.ports
        )

    def __str__(self) -> str:
        if self.name is None:
            return self.text
        ips = ", ".join(str(n.network_address) for n in self.networks)
        return f"{self.text} ({ips})"


def is_address(host: str) -> bool:
    """Whether a normalized host is an IPv4 address or CIDR, not a name."""
    return host.rpartition(".")[2].partition("/")[0].isdecimal()


def split(value: str) -> tuple[str, tuple[int, ...]]:
    """The normalized host and ports of HOST[:PORT,...], without resolving."""
    host, sep, given = value.lower().partition(":")
    ports: set[int] = set()
    for port in given.split(",") if sep else ():
        if not (port.isascii() and port.isdecimal() and str(int(port)) == port):
            raise ValueError(f"Invalid TCP port in {value!r}")
        if not 1 <= int(port) <= 65535:
            raise ValueError(f"Invalid TCP port in {value!r}")
        ports.add(int(port))
    try:
        net = ipaddress.IPv4Network(host)
    except ValueError:
        pass
    else:
        if net.network_address == ipaddress.IPv4Address(LOCAL):
            if host != LOCAL or not sep or "," in given or ports & RESERVED:
                raise ValueError("Use 127.0.0.1 with one non-reserved port")
        shown = str(net.network_address if net.prefixlen == 32 else net)
        return shown, tuple(sorted(ports))
    labels = host.split(".")
    if (
        not host.isascii()
        or len(host) > 253
        or labels[-1].isdecimal()
        or not all(re.fullmatch(LABEL, label) for label in labels)
    ):
        raise ValueError(f"Expected an IPv4 address, CIDR or host name: {value!r}")
    return host, tuple(sorted(ports))


def key(value: str) -> str:
    """The normalized form that names a grant, as shown and revoked."""
    host, ports = split(value)
    return host + (":" + ",".join(map(str, ports)) if ports else "")


def mapping(value: str) -> tuple[int, int]:
    """Pod port and host port. Never pass arbitrary text to socat."""
    if not re.fullmatch(r"[1-9][0-9]{0,4}(:[1-9][0-9]{0,4})?", value):
        raise ValueError("Expected PORT[:HOSTPORT]")
    pod, _, host = value.partition(":")
    ports = int(pod), int(host or pod)
    if max(ports) > 65535 or set(ports) & RESERVED:
        raise ValueError("Invalid or reserved port")
    return ports


def own_addresses() -> list[ipaddress.IPv4Network]:
    """This host's interface addresses, which would expose its services."""
    rows = json.loads(
        subprocess.check_output(
            ["ip", "-j", "-4", "addr", "show"], env={**os.environ, "PATH": SBIN}
        )
    )
    return [
        ipaddress.IPv4Network(info["local"])
        for row in rows
        for info in row.get("addr_info", [])
        if "local" in info
    ]


def parse(value: str) -> Grant:
    """A grant, with host names resolved here on the host."""
    host, ports = split(value)
    text = key(value)
    try:
        networks = (ipaddress.IPv4Network(host),)
        name = None
    except ValueError:
        try:
            answers = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
        except OSError as error:
            raise ValueError(f"Cannot resolve {host!r}") from error
        found = dict.fromkeys(str(a[4][0]) for a in answers)
        networks = tuple(ipaddress.IPv4Network(ip) for ip in found)
        name = host
    if name is None and host == LOCAL:
        return Grant(text, None, networks, ports, local=True)
    if not networks or not all(any(n.subnet_of(p) for p in PRIVATE) for n in networks):
        raise ValueError(f"Grants must be private addresses: {text}")
    # A range may contain the host: Forward refuses its addresses instead.
    own = own_addresses()
    if any(n.prefixlen == 32 and n in own for n in networks):
        raise ValueError(f"Refusing this host's own address: {text}")
    return Grant(text, name, networks, ports)


def original(sock: socket.socket) -> tuple[str, int]:
    """The address the client connected to before the redirect."""
    raw = sock.getsockopt(socket.SOL_IP, SO_ORIGINAL_DST, 16)
    port, ip = struct.unpack("!2xH4s8x", raw)
    return socket.inet_ntoa(ip), port


def nsenter(pid: int) -> list[str]:
    return ["podman", "unshare", "nsenter", "-t", str(pid), "-n"]


LISTEN = """
import array, socket, sys
address = ("127.0.0.1", int(sys.argv[1]))
with socket.socket(fileno=0) as out, socket.create_server(address) as s:
    fds = array.array("i", [s.fileno()])
    out.sendmsg([b"l"], [(socket.SOL_SOCKET, socket.SCM_RIGHTS, fds)])
"""


def listen(pid: int, port: int = 0) -> socket.socket:
    """A loopback listener in the container's network namespace, held here."""
    ours, theirs = socket.socketpair()
    with ours, theirs:
        subprocess.run(
            [*nsenter(pid), sys.executable, "-I", "-c", LISTEN, str(port)],
            stdin=theirs.fileno(),
            check=True,
            timeout=30,
        )
        _, fds, _, _ = socket.recv_fds(ours, 1, 1)
    if len(fds) != 1:
        raise ValueError("No listener from the container's network namespace")
    return socket.socket(fileno=fds[0])


APPLY = """
nft -f -
ip -4 -o addr show dev lo | while read -r _ _ _ net _; do
    if [ "$net" != 127.0.0.1/8 ]; then ip addr del "$net" dev lo; fi
done
for net; do ip addr add "$net" dev lo; done
"""


def configure(pid: int, port: int, grants: Iterable[Grant]) -> None:
    """Replace the approved addresses and redirects in the container."""
    rules: list[str] = []
    networks: list[ipaddress.IPv4Network] = []
    for grant in grants:
        match = "meta l4proto tcp"
        if grant.ports:
            match = "tcp dport { " + ", ".join(map(str, grant.ports)) + " }"
        for net in grant.networks:
            rules.append(f"ip daddr {net} {match} redirect to :{port}")
            networks.append(net)
    ruleset = "\n".join(
        [
            "table ip t3pod {}",
            "delete table ip t3pod",
            "table ip t3pod {",
            "chain out {",
            "type nat hook output priority -100; policy accept;",
            *rules,
            "}",
            "}",
            "",
        ]
    )
    subprocess.run(
        [
            *nsenter(pid),
            "sh",
            "-ec",
            APPLY,
            "sh",
            *map(str, ipaddress.collapse_addresses(networks)),
        ],
        input=ruleset,
        text=True,
        check=True,
        timeout=30,
        env={**os.environ, "PATH": SBIN},
    )


def write_hosts(path: str, grants: Iterable[Grant]) -> None:
    """Name approved hosts in the container's Podman-managed /etc/hosts."""
    # The agent can write this file, or take away its permissions, in the
    # default profile: read it as Podman's user namespace root, tolerantly.
    current = subprocess.check_output(["podman", "unshare", "cat", path], timeout=30)
    lines = [
        line
        for line in current.decode(errors="replace").splitlines()
        if not line.endswith(MARK)
    ]
    for grant in grants:
        if grant.name:
            for net in grant.networks:
                lines.append(f"{net.network_address}\t{grant.name}\t{MARK}")
    # Rewrite in place: the container's bind mount keeps the same file. With
    # keep-id the file belongs to a subordinate ID.
    subprocess.run(
        ["podman", "unshare", "tee", path],
        input="\n".join(lines) + "\n",
        text=True,
        stdout=subprocess.DEVNULL,
        check=True,
        timeout=30,
    )


def pump(src: socket.socket, dst: socket.socket) -> None:
    with contextlib.suppress(OSError):
        while data := src.recv(65536):
            dst.sendall(data)
    # Pass the end of the stream on; the other direction may still be open.
    with contextlib.suppress(OSError):
        dst.shutdown(socket.SHUT_WR)


class Forward(socketserver.BaseRequestHandler):
    def handle(self):
        relay = cast(Relay, self.server)
        client = cast(socket.socket, self.request)
        try:
            with relay.connection(client) as upstream:
                back = threading.Thread(
                    target=pump, args=(upstream, client), daemon=True
                )
                back.start()
                pump(client, upstream)
                back.join(LINGER)
                close((client, upstream))
                back.join()
        except (OSError, ValueError, subprocess.SubprocessError):
            pass


def close(pair: tuple[socket.socket, ...]) -> None:
    for sock in pair:
        with contextlib.suppress(OSError):
            sock.shutdown(socket.SHUT_RDWR)


class Relay(socketserver.ThreadingTCPServer):
    """Accepts on the listener in the container's network namespace."""

    daemon_threads = True

    def __init__(self, listener: socket.socket, control: "Control"):
        self.control = control
        self.slots = control.slots
        super().__init__(listener.getsockname(), Forward, bind_and_activate=False)
        self.socket.close()
        self.socket = listener

    @contextlib.contextmanager
    def connection(self, client: socket.socket):
        target = original(client)
        if not self.control.permitted(target) or self.control.own(target[0]):
            raise ValueError("Not granted")
        with socket.create_connection(target, timeout=3) as upstream:
            upstream.settimeout(None)
            with self.control.track(target, client, upstream):
                yield upstream

    def verify_request(self, request: object, client_address: object) -> bool:
        # Bound host threads and sockets: refuse at once beyond the limit.
        return self.slots.acquire(blocking=False)

    def process_request(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


class Loopback(Relay):
    """One explicit binding. Revocation also invalidates in-flight dials."""

    def __init__(self, listener: socket.socket, control: "Control", pod: int | None):
        super().__init__(listener, control)
        self.pod = pod
        self.closed = False
        self.pairs: set[tuple[socket.socket, socket.socket]] = set()

    @contextlib.contextmanager
    def connection(self, client: socket.socket):
        if self.pod is None:
            upstream = socket.create_connection(
                (LOCAL, self.server_address[1]), timeout=3
            )
        else:
            upstream = self.control.session.connect(self.pod)
        with upstream:
            upstream.settimeout(None)
            pair = client, upstream
            with self.control.lock:
                if self.closed:
                    raise ValueError("Forward withdrawn")
                self.pairs.add(pair)
            try:
                yield upstream
            finally:
                with self.control.lock:
                    self.pairs.remove(pair)

    def stop(self):
        with self.control.lock:
            self.closed = True
            for pair in self.pairs:
                close(pair)
        self.shutdown()
        self.server_close()


class Manage(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(30)
        try:
            line = self.rfile.readline(1024)
            if not line.endswith(b"\n"):
                raise ValueError("Invalid TCP command")
            command = line[:-1].decode("ascii")
            result = cast(Control, self.server).apply(command)
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            result = f"Error: {error}"
        self.wfile.write((result + "\n").encode())


class Control(socketserver.UnixStreamServer):
    """Process host requests serially. The container has no grant socket."""

    def __init__(self, path: str, session: Endpoint):
        self.session = session
        self.slots = threading.BoundedSemaphore(LIMIT)
        self.forwards: dict[tuple[int, int], Loopback] = {}
        self.reverse: dict[str, Loopback] = {}
        self.grants: dict[str, Grant] = {}
        self.lock = threading.Lock()
        self.active: dict[tuple[socket.socket, ...], tuple[str, int]] = {}
        self.relay: Relay | None = None
        self.hosts = ""
        self.pid = 0
        self.owned: tuple[float, list[ipaddress.IPv4Network]] = (0.0, [])
        super().__init__(path, Manage)

    def own(self, ip: str) -> bool:
        """Whether ``ip`` is now one of this host's addresses."""
        with self.lock:
            read, owned = self.owned
            if time.monotonic() - read > OWN_TTL:
                owned = own_addresses()
                self.owned = time.monotonic(), owned
        return ipaddress.IPv4Network(ip) in owned

    def permitted(self, target: tuple[str, int]) -> bool:
        with self.lock:
            return any(not g.local and g.permits(*target) for g in self.grants.values())

    @contextlib.contextmanager
    def track(
        self, target: tuple[str, int], client: socket.socket, upstream: socket.socket
    ):
        # Recheck after connect, so a revoke during the dial still applies.
        with self.lock:
            if not any(
                not g.local and g.permits(*target) for g in self.grants.values()
            ):
                raise ValueError("Grant withdrawn")
            self.active[client, upstream] = target
        try:
            yield
        finally:
            with self.lock:
                del self.active[client, upstream]

    def confirm(self, removing: bool = False) -> bool:
        """Whether Podman says this container lifetime continues. If it says
        otherwise, clear all access. Without an answer, access stays and can
        only be removed."""
        state = self.session.state()
        if state is None and not removing:
            raise ValueError("Podman did not answer. Try again")
        if state is not None and state != self.session.started:
            self.clear()
            raise ValueError("Container lifetime changed")
        return state is not None

    def inspect(self):
        try:
            info = subprocess.check_output(
                [
                    *("podman", "container", "inspect", self.session.cid),
                    *("-f", "{{.State.Pid}} {{.HostsPath}}"),
                ],
                text=True,
                timeout=30,
            ).split(" ", 1)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            self.confirm()  # Clears all access if the container is gone.
            raise
        pid, hosts = int(info[0]), info[1].strip()
        if pid <= 0:
            self.clear()
            raise ValueError("Container lifetime changed")
        self.confirm()
        self.pid, self.hosts = pid, hosts

    def start(self):
        self.inspect()
        self.relay = Relay(listen(self.pid), self)
        threading.Thread(target=self.relay.serve_forever, daemon=True).start()

    def commit(self, grants: dict[str, Grant]):
        with self.lock:
            self.grants = grants
            for pair, target in self.active.items():
                if not any(g.permits(*target) for g in grants.values()):
                    close(pair)

    def update(self, grants: dict[str, Grant], confirmed: bool = True) -> str:
        """Apply ``grants``. Return a warning if the container's side was not
        updated, as when its lifetime is not ``confirmed``."""
        # Dedicated listeners avoid redirecting an occupied pod port or
        # adding the host loopback address to the private-address rules.
        local = {k: g for k, g in grants.items() if g.local}
        private = [g for g in grants.values() if not g.local]
        for key in self.reverse.keys() - local.keys():
            self.reverse.pop(key).stop()
        for key in local.keys() - self.reverse.keys():
            if any(local[key].ports[0] in ports for ports in self.forwards):
                raise ValueError("Host port already forwarded")
            self.inspect()
            port = local[key].ports[0]
            try:
                listener = listen(self.pid, port)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
                raise ValueError(
                    f"Cannot listen on 127.0.0.1:{port} in the pod. "
                    "Check whether the port is in use."
                ) from None
            self.reverse[key] = self.bind(listener, None)
        if private == [g for g in self.grants.values() if not g.local]:
            self.commit(grants)
            return ""
        if not confirmed:
            # The PID and hosts path could now belong to something else. Stale
            # rules only lead to the relay, which refuses what is not granted.
            self.commit(grants)
            return (
                " (warning: Podman did not answer, so the workspace's redirect "
                "rules and /etc/hosts may be stale until the next change to a "
                "private address)"
            )
        if self.relay is None:
            self.start()
        assert self.relay
        # The host's check comes first, so a revoke applies even if the
        # container's rules or /etc/hosts cannot be changed.
        previous = self.grants
        self.commit(grants)
        try:
            configure(self.pid, self.relay.server_address[1], private)
        except (OSError, subprocess.SubprocessError) as error:
            if grants.keys() - previous.keys():
                self.commit(previous)
                raise
            raise ValueError(
                "Revoked on the host, which refuses its connections, but the "
                f"workspace's redirect rules may be stale: {error}"
            ) from error
        try:
            write_hosts(self.hosts, private)
        except (OSError, subprocess.SubprocessError) as error:
            return f" (warning: /etc/hosts not updated: {error})"
        return ""

    def bind(self, listener: socket.socket, pod: int | None) -> Loopback:
        try:
            self.confirm()
            server = Loopback(listener, self, pod)
            threading.Thread(
                target=server.serve_forever, args=(0.05,), daemon=True
            ).start()
            return server
        except BaseException:
            listener.close()
            raise

    def forward(self, action: str, value: str) -> str:
        if value or action == "unforward":
            ports = mapping(value)
            pod, host = ports
            if action == "unforward":
                if ports not in self.forwards:
                    raise ValueError("Not forwarded")
                self.forwards.pop(ports).stop()
            else:
                if (
                    f"{LOCAL}:{host}" in self.reverse
                    or f"{LOCAL}:{pod}" in self.reverse
                ):
                    raise ValueError("Port already granted")
                listener = socket.create_server((LOCAL, host))
                self.forwards[ports] = self.bind(listener, pod)
        shown = "; ".join(f"{pod}:{host}" for pod, host in self.forwards)
        return "Forwards: " + (shown or "none")

    def apply(self, command: str) -> str:
        action, _, value = command.partition(" ")
        confirmed = self.confirm(removing=action in ("revoke", "unforward"))
        warning = ""
        if command != "list":
            if action in ("forward", "unforward"):
                return self.forward(action, value)
            if action == "grant":
                grant = parse(value)
                if grant.text in self.grants:
                    raise ValueError("Already granted")
                warning = self.update(self.grants | {grant.text: grant})
            elif action == "revoke":
                text = key(value)
                if text not in self.grants:
                    raise ValueError("Not granted")
                warning = self.update(
                    {k: g for k, g in self.grants.items() if k != text}, confirmed
                )
            else:
                raise ValueError("Invalid action")
        with self.lock:
            shown = "; ".join(map(str, self.grants.values()))
        return "TCP grants: " + (shown or "none") + warning

    def server_close(self):
        super().server_close()
        self.clear()

    def clear(self):
        for server in (*self.forwards.values(), *self.reverse.values()):
            server.stop()
        self.forwards.clear()
        self.reverse.clear()
        relay, self.relay = self.relay, None
        if relay is not None:
            relay.shutdown()
            relay.server_close()
        with self.lock:
            self.grants = {}
            for pair in self.active:
                close(pair)


@contextlib.contextmanager
def control(folder: Path, grants: Sequence[Grant] = (), forwards: Sequence[str] = ()):
    with (
        address(folder, "tcp") as path,
        Control(path, Endpoint(folder.name)) as server,
    ):
        if grants and (warning := server.update({g.text: g for g in grants})):
            print("t3-pod:" + warning, file=sys.stderr)
        for value in forwards:
            server.forward("forward", value)
        yield server


def request(folder: Path, command: str) -> str:
    with address(folder, "tcp") as path, socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(60)
        sock.connect(path)
        sock.sendall(command.encode("ascii") + b"\n")
        with sock.makefile("rb") as reply:
            result = reply.readline().decode()
        prefix = (
            "Forwards: "
            if command.startswith(("forward", "unforward"))
            else "TCP grants: "
        )
        if not result.endswith("\n") or not result.startswith(prefix):
            raise ValueError(result.strip() or "TCP control unavailable")
        return result.removesuffix("\n")
