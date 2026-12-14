"""Host-side CONNECT proxy with IPv4 destination checks on every tunnel."""

import ipaddress
import json
import re
import selectors
import socket
import socketserver
import subprocess
from pathlib import Path
from typing import cast


def routes():
    rows = json.loads(
        subprocess.check_output(["ip", "-j", "-4", "route", "show", "table", "all"])
    )
    return [
        ipaddress.IPv4Network(row["dst"], strict=False)
        for row in rows
        if row.get("dst", "default") != "default"
    ]


def permitted(ip: str, excluded: list[ipaddress.IPv4Network]):
    addr = ipaddress.IPv4Address(ip)
    return (
        addr.is_global
        and not addr.is_multicast
        and not any(addr in n for n in excluded)
    )


def destination(authority: str, allowed: set[str] | None):
    # Accept DNS names only. No search domains, literal IPs or alternate ports.
    if not authority.endswith(":443"):
        return None
    host = authority[:-4].lower()
    labels = host.split(".")
    if (
        len(host) > 253
        or len(labels) < 2
        or not re.fullmatch("[a-z]{2,63}", labels[-1])
        or labels[-1]
        in {"lan", "local", "internal", "localhost", "home", "arpa", "invalid", "test"}
        or any(
            not re.fullmatch("[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in labels
        )
    ):
        return None
    if allowed is not None and not any(
        host == rule or (rule.startswith("*.") and host.endswith(rule[1:]))
        for rule in allowed
    ):
        return None
    return host


def resolve(host: str) -> tuple[str, int] | None:
    # Recheck all answers and host routes for each tunnel, including redirects.
    answers = socket.getaddrinfo(host + ".", 443, socket.AF_INET, socket.SOCK_STREAM)
    excluded = routes()
    ips = [str(a[4][0]) for a in answers]
    if ips and all(permitted(ip, excluded) for ip in ips):
        return ips[0], 443
    return None


def tunnel(left: socket.socket, right: socket.socket):
    with selectors.DefaultSelector() as sel:
        sel.register(left, selectors.EVENT_READ, right)
        sel.register(right, selectors.EVENT_READ, left)
        while ready := sel.select(timeout=300):
            for key, _ in ready:
                data = cast(socket.socket, key.fileobj).recv(65536)
                if not data:
                    return
                key.data.sendall(data)


class Connect(socketserver.BaseRequestHandler):
    def handle(self):
        sock = self.request
        sock.settimeout(10)
        try:
            with sock.makefile("rb") as src:
                line = src.readline(1024).split()
                if (
                    len(line) != 3
                    or line[0] != b"CONNECT"
                    or line[2] not in (b"HTTP/1.0", b"HTTP/1.1")
                ):
                    sock.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
                    return
                host = destination(
                    line[1].decode("ascii"), cast(Broker, self.server).allowed
                )
                for _ in range(64):
                    if src.readline(4096) == b"\r\n":
                        break
                else:
                    return
                target = resolve(host) if host else None
                if not target:
                    sock.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
                    return
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as upstream:
                    upstream.settimeout(15)
                    upstream.connect(target)

                    sock.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                    tunnel(sock, upstream)
        except (OSError, ValueError, subprocess.SubprocessError):
            return


class Broker(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, path: Path, allowed: set[str] | None):
        self.allowed = allowed
        super().__init__(str(path), Connect)
