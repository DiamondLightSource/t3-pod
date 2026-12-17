"""Opt-in offline checks on a local Linux host with a prebuilt image."""

import argparse
import os
import socket
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from t3_pod import hardening, window
from t3_pod.runtime import workspace_image

# Run the image's loopback forwarding command against a one-shot Unix
# listener. After the control succeeds the listener is gone.
PROBE = """
import os, socket, subprocess, time
from pathlib import Path

assert (os.getuid(), os.getgid()) == (0, 0)
status = Path('/proc/self/status').read_text()
assert 'CapEff:\t00000000800000cb' in status and 'NoNewPrivs:\t1' in status
# Chrome's sandbox calls chroot in a user namespace, without container privilege.
subprocess.run(['unshare', '--map-root-user', 'chroot', '/', 'true'], check=True)
assert socket.if_nameindex() == [(1, 'lo')]
assert Path('input').read_text() == 'host'
Path('output').write_text('container')
relay = subprocess.Popen(['socat', 'TCP-LISTEN:8181,bind=127.0.0.1,reuseaddr,fork',
                          'UNIX-CONNECT:/egress/proxy'], stderr=subprocess.DEVNULL)
for i in range(50):
    try:
        control = socket.create_connection(('127.0.0.1', 8181), timeout=2)
        break
    except ConnectionRefusedError:
        time.sleep(.05)
else:
    raise RuntimeError('relay did not start')
with control:
    assert control.makefile('rb').readline() == b'fixture\\n'
with socket.create_connection(('127.0.0.1', 8181), timeout=2) as client:
    try:
        client.sendall(b'CONNECT fixture.example.org:443 HTTP/1.1\\r\\n\\r\\n')
        assert client.recv(1) == b''
    except ConnectionResetError:
        pass
assert relay.poll() is None
"""


def check_container(project: Path, root: Path):
    image = workspace_image()
    folder = f"/workspaces/{project.name}"
    bridge = root / "bridge"
    bridge.mkdir()
    seccomp = root / "seccomp.json"
    seccomp.write_text(hardening.seccomp_profile())
    (project / "input").write_text("host")
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(bridge / "proxy"))
        listener.listen()

        def respond():
            conn, _ = listener.accept()
            with conn:
                listener.close()
                conn.sendall(b"fixture\n")

        threading.Thread(target=respond, daemon=True).start()
        subprocess.run(
            [
                "podman",
                "--remote=false",
                "run",
                "--rm",
                # The default profile: root with six capabilities.
                *hardening.run_args(False, seccomp),
                "--mount",
                f"type=bind,src={project},dst={folder},bind-nonrecursive",
                f"--workdir={folder}",
                "--mount",
                f"type=bind,src={bridge},dst=/egress,ro,bind-nonrecursive",
                "--entrypoint=python3",
                image,
                "-I",
                "-c",
                PROBE,
            ],
            check=True,
        )
    output = project / "output"
    assert output.read_text() == "container"
    assert (output.stat().st_uid, output.stat().st_gid) == (os.getuid(), os.getgid())


def check_browser(profile: Path):
    window.check()
    browser = window.find_browser(os.environ)
    assert browser, "Chromium browser required"
    window.restrict(profile)
    reached = threading.Event()

    class Fixture(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            if self.path == "/ready":
                reached.set()
            else:
                self.wfile.write(b"<script>fetch('/ready')</script>")

    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_port
        command = window.browser_command(browser, profile, port)
        command.insert(1, "--headless")
        deadline = time.monotonic() + 30
        with window.Confined(port) as confined:
            confined.run(
                command,
                quiet=True,
                until=lambda: reached.is_set() or time.monotonic() > deadline,
            )
        server.shutdown()
    assert reached.is_set(), "Confined browser failed to load fixture"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-parent", type=Path)
    parser.add_argument("--require-selinux", action="store_true")
    args = parser.parse_args()
    if (
        not __debug__
        or not os.getuid()
        or os.getenv("CONTAINER_HOST")
        or os.getenv("CONTAINER_CONNECTION")
    ):
        raise SystemExit("Use local rootless Podman and Python without optimization")
    security = subprocess.check_output(
        [
            "podman",
            "--remote=false",
            "info",
            "--format",
            "{{.Host.Security.Rootless}} {{.Host.Security.SELinuxEnabled}}",
        ],
        text=True,
    )
    rootless, labels = security.split()
    assert rootless == "true"
    enforcing = Path("/sys/fs/selinux/enforce")
    mode = enforcing.read_text().strip() if enforcing.exists() else "unknown"
    print(f"Rootless Podman, SELinux enabled={labels}, enforce={mode}", flush=True)
    if args.require_selinux and (labels != "true" or mode != "1"):
        raise SystemExit("Enforcing SELinux with Podman labelling required")
    with tempfile.TemporaryDirectory() as folder:
        with tempfile.TemporaryDirectory(dir=args.project_parent) as project:
            check_container(Path(project).resolve(), Path(folder))
        print("Ownership, isolated network and proxy loss passed", flush=True)
        check_browser(Path(folder) / "browser")
        print("Namespace and headless browser passed")
