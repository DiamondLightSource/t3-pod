"""Relay to an inspected container ID for one container lifetime."""

import re
import socket
import subprocess
import threading
from collections.abc import Sequence


class Endpoint:
    def __init__(self, cid: str, socat: Sequence[str] = ("/usr/bin/socat",)):
        if not re.fullmatch("[0-9a-f]{64}", cid):
            raise ValueError("expected inspected full container ID")
        self.cid = cid
        self.socat = list(socat)
        self.started = self.state()
        if not self.started:
            raise ConnectionRefusedError

    def state(self):
        try:
            return subprocess.check_output(
                [
                    "podman",
                    "container",
                    "inspect",
                    "-f",
                    "{{if .State.Running}}{{.State.StartedAt}}{{end}}",
                    self.cid,
                ],
                stderr=subprocess.DEVNULL,
                timeout=5,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            return None

    def changed(self):
        return self.state() != self.started

    def connect(self):
        if self.changed():
            raise ConnectionRefusedError
        client, peer = socket.socketpair()
        try:
            with peer:
                proc = subprocess.Popen(
                    [
                        "podman",
                        "exec",
                        "-i",
                        self.cid,
                        *self.socat,
                        "-",
                        "TCP:127.0.0.1:3773",
                    ],
                    stdin=peer.fileno(),
                    stdout=peer.fileno(),
                    stderr=subprocess.DEVNULL,
                )
            threading.Thread(target=proc.wait, daemon=True).start()
            if self.changed():
                raise ConnectionRefusedError
            return client
        except BaseException:
            client.close()
            raise
