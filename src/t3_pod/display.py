"""t3-pod display: the pod's own X display, shown by the host's xpra client.

The pod runs an Xpra server with a virtual X display (t3-display in the
image). The host's ``xpra attach`` reaches it through a forward on host
loopback, with a password made for that server. Everything but pixels,
keyboard and mouse is turned off, though the client still sends some host
details. The pod never sees the host's X server.
"""

import contextlib
import os
import re
import select
import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import Generator
from pathlib import Path

from . import relay
from .runtime import Workspace

# t3-display's TCP port in the pod.
PORT = 14500
DOCS = "https://diamondlightsource.github.io/t3-pod/main/how-to/x11-apps.html"
# The client's side of the image's xpra.conf: nothing but pixels and input.
LOCKDOWN = (
    "--mmap=no",
    "--clipboard=no",
    "--file-transfer=no",
    "--open-files=no",
    "--open-url=no",
    "--printing=no",
    "--notifications=no",
    "--speaker=disabled",
    "--microphone=disabled",
    "--webcam=no",
    "--remote-logging=no",
    # A lost connection ends the client, so its port is not retried later.
    "--reconnect=no",
    # Not the host's X resources, tray or bell.
    "--xsettings=no",
    "--system-tray=no",
    "--bell=no",
)


def attach_command(xpra: str, port: int, password: Path) -> list[str]:
    return [
        xpra,
        "attach",
        # The dedicated image runs Xpra as root and checks the remote username.
        f"tcp://root@127.0.0.1:{port}",
        # Only this file: no Kerberos or GSS, and no password-file from the
        # host's own xpra configuration, which the client would try first.
        f"--challenge-handlers=file:filename={password}",
        *LOCKDOWN,
    ]


def free_port() -> int:
    """A host loopback port that is free now, for the forward to take."""
    with socket.socket() as sock:
        sock.bind((relay.LOCAL, 0))
        return sock.getsockname()[1]


@contextlib.contextmanager
def password_file(password: bytes) -> Generator[Path]:
    fd, name = tempfile.mkstemp(prefix="t3-pod-xpra-")
    path = Path(name)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(password)
        yield path
    finally:
        path.unlink(missing_ok=True)


@contextlib.contextmanager
def forwarded(folder: Path) -> Generator[int]:
    """Publish t3-display's port on a free host port while in use."""
    host = free_port()
    try:
        relay.request(folder, f"forward {PORT}:{host}")
    except BaseException:
        # Ctrl-C can land after the relay has published the port.
        with contextlib.suppress(OSError, ValueError):
            relay.request(folder, f"unforward {PORT}:{host}")
        raise
    try:
        yield host
    finally:
        relay.request(folder, f"unforward {PORT}:{host}")


def start(cid: str) -> bytes:
    """Start the pod's display if needed, and return its password."""
    try:
        subprocess.run(
            ["podman", "exec", cid, "t3-display"],
            # The pod controls this output: keep it off the host terminal.
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=60,
        )
    except subprocess.CalledProcessError as error:
        if error.returncode == 127:
            raise ValueError(
                "This pod's image has no t3-display. Stop the session and "
                "start it again with this version of t3-pod."
            ) from None
        raise ValueError(
            "The pod's display did not start. Run t3-display in the pod to see why."
        ) from None
    password = read_password(cid)
    if not re.fullmatch(rb"[0-9a-f]{64}", password):
        raise ValueError("t3-display gave an unexpected password")
    return password


def read_password(cid: str, timeout: float = 30) -> bytes:
    """t3-display --password's output: at most 65 bytes, within the timeout.
    The pod controls it."""
    reader = subprocess.Popen(
        ["podman", "exec", cid, "t3-display", "--password"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    assert reader.stdout
    fd = reader.stdout.fileno()
    deadline = time.monotonic() + timeout
    data = b""
    try:
        while len(data) <= 64:
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([fd], [], [], left)[0]:
                break
            chunk = os.read(fd, 65 - len(data))
            if not chunk:
                break
            data += chunk
    finally:
        reader.kill()
        reader.stdout.close()
        reader.wait()
    return data


def run_client(command: list[str]) -> int:
    """Run the xpra client, with control characters in its output replaced.
    It prints messages and names that the pod's server chooses."""
    # Not the host's SSH agent path, and no optimisation that would skip
    # the client's asserts.
    drop = ("SSH_AUTH_SOCK", "PYTHONOPTIMIZE")
    env = {k: v for k, v in os.environ.items() if k not in drop}
    # Not the host's icon theme names or colour profile.
    env |= {"XPRA_EXPORT_ICON_DATA": "0", "XPRA_SYNC_ICC": "0"}
    client = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env
    )
    assert client.stdout
    try:
        for line in client.stdout:
            text = line.decode(errors="replace").rstrip("\n")
            print("".join(c if c.isprintable() else "?" for c in text), flush=True)
        return client.wait()
    finally:
        # On SIGTERM or Ctrl-C, end the client so the forward is withdrawn.
        if client.poll() is None:
            client.terminate()
            try:
                client.wait(timeout=5)
            except subprocess.TimeoutExpired:
                client.kill()
                client.wait()
        client.stdout.close()


def show(workspace: Workspace) -> int:
    """Show the pod's X display until the xpra client exits."""
    cid = workspace.current()
    folder = workspace.state / cid
    if (folder / "devcontainer").exists():
        raise ValueError("t3-pod display needs the dedicated t3-pod image")
    xpra = shutil.which("xpra")
    if not xpra:
        raise ValueError(f"Install xpra on the host. See {DOCS}")
    password = start(cid)
    with password_file(password) as path, forwarded(folder) as port:
        print(
            f"Showing display :100 of pod {workspace.pod_name}. Programs started "
            "in the pod open their windows here. Press Ctrl-C to stop.",
            flush=True,
        )
        return run_client(attach_command(xpra, port, path))
