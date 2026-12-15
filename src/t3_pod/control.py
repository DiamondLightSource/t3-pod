"""Host-only control socket in the container-specific grant directory."""

import contextlib
import json
import os
import socket
import socketserver
from pathlib import Path
from typing import Literal, TypeGuard, cast

from .proxy import Policy, parse_allowed


@contextlib.contextmanager
def address(folder: Path, name: Literal["https", "tcp", "archive"] = "https"):
    # The container ID alone takes 64 of Linux's 107 Unix path bytes.
    fd = os.open(folder, os.O_DIRECTORY)
    try:
        yield f"/proc/self/fd/{fd}/{name}"
    finally:
        os.close(fd)


def strings(value: object) -> TypeGuard[list[str]]:
    return isinstance(value, list) and all(
        isinstance(item, str) for item in cast(list[object], value)
    )


class Change(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(3)
        try:
            payload = self.rfile.read(65537)
            if len(payload) > 65536:
                raise ValueError("Policy command too large")
            data = json.loads(payload)
            if not strings(data) or not data:
                raise ValueError("Invalid command")
            rules = cast(Control, self.server).policy.update(data[0], data[1:])
            reply = None if rules is None else sorted(rules)
        except ValueError as exc:
            reply = str(exc)
        self.wfile.write(json.dumps(reply).encode())


class Control(socketserver.UnixStreamServer):
    def __init__(self, path: str, policy: Policy):
        self.policy = policy
        super().__init__(path, Change)


def command(folder: Path, action: str, values: list[str]) -> set[str] | None:
    payload = json.dumps([action, *values]).encode()
    if len(payload) > 65536:
        raise ValueError("Policy command too large")
    with address(folder) as path, socket.socket(socket.AF_UNIX) as client:
        client.settimeout(5)
        client.connect(path)
        client.sendall(payload)
        client.shutdown(socket.SHUT_WR)
        with client.makefile("rb") as stream:
            reply = json.load(stream)
    if isinstance(reply, str):
        raise ValueError(reply)
    if reply is None and action in ("list", "reset"):
        return None
    if not strings(reply):
        raise ValueError("Invalid policy response")
    rules = parse_allowed(reply)
    if action == "set" and rules != parse_allowed(values):
        raise ValueError("Policy replacement was not confirmed")
    return rules
