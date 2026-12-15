"""Use the server's one-time pairing fragment on first browser launch."""

import re
import subprocess
from pathlib import Path

from .endpoint import Endpoint


def browser_url(endpoint: Endpoint, profile: Path, log: Path | None = None):
    base = "http://127.0.0.1:3773/"
    marker = profile / "pairing-attempt"
    if marker.exists() and marker.read_text() == endpoint.cid:
        return base
    # A devcontainer's T3 runs under exec, which the launcher logs.
    output = (
        log.read_bytes()
        if log
        else subprocess.check_output(
            ["podman", "logs", endpoint.cid], stderr=subprocess.STDOUT, timeout=10
        )
    )
    tokens = re.findall(
        rb"pairingUrl: http://127\.0\.0\.1:3773/pair#token=([A-Za-z0-9_-]+)", output
    )
    if not tokens or endpoint.changed():
        raise RuntimeError("No pairing link for the running server")
    marker.write_text(endpoint.cid)
    return base + "pair#token=" + tokens[-1].decode()
