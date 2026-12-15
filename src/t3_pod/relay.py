"""Session-local TCP grants. Only data sockets enter the workspace."""

import contextlib
import ipaddress
import socket
import socketserver
import threading
from pathlib import Path
from typing import cast

from .control import address
from .endpoint import Endpoint
from .proxy import tunnel


def endpoint(value: str) -> tuple[str, int]:
    host, _, port = value.partition(":")
    ip = ipaddress.IPv4Address(host)
    if (
        ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or host.startswith("0.")
        or not port.isascii()
        or not port.isdecimal()
        or not 1 <= int(port) <= 65535
        or str(int(port)) != port
    ):
        raise ValueError("Expected a unicast device IPv4 address and TCP port")
    return host, int(port)


class Forward(socketserver.BaseRequestHandler):
    def handle(self):
        relay = cast(Relay, self.server)
        client = cast(socket.socket, self.request)
        with socket.socket() as upstream:
            try:
                with relay.lock:
                    if relay.closed:
                        return
                    upstream.settimeout(3)
                    upstream.connect(relay.target)
                    relay.active.add(upstream)
                upstream.settimeout(15)
                client.settimeout(15)
                tunnel(client, upstream)
            except (OSError, ValueError):
                pass
            finally:
                with relay.lock:
                    relay.clients.discard(client)
                    relay.active.discard(upstream)


class Relay(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path: Path, target: tuple[str, int], session: Endpoint):
        self.path = path
        self.session = session
        self.target = target
        self.lock = threading.Lock()
        self.clients: set[socket.socket] = set()
        self.active: set[socket.socket] = set()
        self.closed = False
        super().__init__(str(path), Forward)

    def verify_request(self, request: object, client_address: object) -> bool:
        # Check the container lifetime on the accept thread, before spawning
        # workers. Bound host resources to 32 pairs of sockets per device.
        with self.lock:
            if self.closed or len(self.clients) >= 32:
                return False
        if self.session.changed():
            return False
        with self.lock:
            self.clients.add(cast(socket.socket, request))
        return True

    def revoke(self):
        self.closed = True
        self.shutdown()
        self.server_close()
        self.path.unlink(missing_ok=True)
        # Serialize with connect so even an in-flight dial ends before the reply.
        with self.lock:
            for stream in self.clients | self.active:
                with contextlib.suppress(OSError):
                    stream.shutdown(socket.SHUT_RDWR)


class Manage(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        try:
            line = self.rfile.readline(128)
            if not line.endswith(b"\n"):
                raise ValueError("Invalid TCP command")
            command = line[:-1].decode("ascii")
            result = cast(Control, self.server).apply(command)
        except (ValueError, OSError) as error:
            result = f"Error: {error}"
        self.wfile.write((result + "\n").encode())


class Control(socketserver.UnixStreamServer):
    """Process host requests serially. No control protocol on data sockets."""

    def __init__(self, path: str, bridge: Path, session: Endpoint):
        self.bridge = bridge
        self.session = session
        self.grants: dict[str, Relay] = {}
        super().__init__(path, Manage)

    def apply(self, command: str) -> str:
        if self.session.changed():
            self.clear()
            raise ValueError("Container lifetime changed")
        if command != "list":
            action, _, value = command.partition(" ")
            target = endpoint(value)
            if action == "grant" and value not in self.grants:
                relay = Relay(
                    self.bridge / ("tcp-" + value.replace(":", "-")),
                    target,
                    self.session,
                )
                threading.Thread(target=relay.serve_forever, daemon=True).start()
                self.grants[value] = relay
            elif action == "revoke" and value in self.grants:
                self.grants.pop(value).revoke()
            else:
                raise ValueError("Invalid action or grant state")
        return "TCP grants: " + (", ".join(sorted(self.grants)) or "none")

    def server_close(self):
        super().server_close()
        self.clear()

    def clear(self):
        for relay in self.grants.values():
            relay.revoke()
        self.grants.clear()


@contextlib.contextmanager
def control(folder: Path, bridge: Path):
    with (
        address(folder, "tcp") as path,
        Control(path, bridge, Endpoint(folder.name)) as server,
    ):
        yield server


def request(folder: Path, command: str) -> str:
    with address(folder, "tcp") as path, socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(20)
        sock.connect(path)
        sock.sendall(command.encode("ascii") + b"\n")
        with sock.makefile("rb") as reply:
            result = reply.readline().decode()
        if not result.endswith("\n") or not result.startswith("TCP grants: "):
            raise ValueError(result.strip() or "TCP control unavailable")
        grants = result.removeprefix("TCP grants: ").removesuffix("\n")
        if grants != "none":
            for value in grants.split(", "):
                endpoint(value)
        return result.removesuffix("\n")
