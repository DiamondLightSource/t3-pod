"""Opt-in rootless Podman test of transparent TCP grants. Synthetic endpoints only.

Usage: python -m tests.relay_smoke [dedicated|devcontainer] [default|strict] [DIR]

Host fixtures listen on this host's LAN address: a telnet-like echo service
and an ssh-like banner on granted ports, and one port that stays ungranted
until a live grant. Grants refuse the host's own addresses; the test checks
that, then lifts the refusal so the LAN address can stand in for a device.
``pmac-fixture`` resolves to the LAN address on the host side only. DIR
(default: the current directory) holds the disposable project and state, so
it must allow executables, unlike /tmp.
"""

import contextlib
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest.mock import patch

from t3_pod import cli, devcontainer, relay, runtime
from t3_pod.runtime import Workspace, podman

NAME = "pmac-fixture"
DEVCONTAINER = '{"image": "ghcr.io/diamondlightsource/ubuntu-devcontainer:resolute"}'


def lan_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))  # No packet is sent.
        return probe.getsockname()[0]


class Fixture:
    """A host listener that answers each connection with ``greet`` and then
    echoes, recording every accepted peer."""

    def __init__(self, ip: str, greet: bytes = b""):
        self.server = socket.create_server((ip, 0))
        self.port = self.server.getsockname()[1]
        self.greet = greet
        self.accepted = 0
        self.open: list[socket.socket] = []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            peer, _ = self.server.accept()
            self.accepted += 1
            self.open.append(peer)
            threading.Thread(target=self.echo, args=(peer,), daemon=True).start()

    def echo(self, peer: socket.socket):
        with peer, contextlib.suppress(OSError):
            peer.sendall(self.greet)
            while data := peer.recv(4096):
                peer.sendall(b"echo:" + data)


def run(cid: str, script: str, check: bool = True) -> str:
    result = subprocess.run(
        ["podman", "exec", "-i", cid, "bash", "-s"],
        input=script,
        text=True,
        capture_output=True,
        timeout=60,
    )
    if check and result.returncode:
        raise AssertionError(f"{script}\n{result.stdout}\n{result.stderr}")
    return result.stdout.strip()


def reach(cid: str, host: str, port: int) -> str:
    """One line through bash's /dev/tcp, or the error."""
    return run(
        cid,
        f"""
        exec 2>&1
        exec 3<>/dev/tcp/{host}/{port}
        echo hello >&3
        IFS= read -r -t 5 line <&3 || line=EOF
        echo "$line"
        """,
        check=False,
    )


@contextlib.contextmanager
def disposable(kind: str, strict: bool, base: Path) -> Generator[Workspace]:
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        state = Path(tmp) / "state"
        project = Path(tmp) / "project"
        project.mkdir()
        if kind == "devcontainer":
            (project / ".devcontainer").mkdir()
            (project / devcontainer.CONFIG).write_text(DEVCONTAINER)
        with (
            patch.object(runtime, "STATE", state),
            patch.object(devcontainer, "STATE", state),
        ):
            workspace = Workspace(project)
            workspace.strict = strict
            try:
                yield workspace
            finally:
                podman("rm", "--ignore", "-f", workspace.name)
                volumes = podman("volume", "ls", "-q", "--filter", "name=^t3-pod-")
                for volume in volumes.split():
                    if volume.startswith(workspace.name + "-"):
                        podman("volume", "rm", volume)


def launch(workspace: Workspace, grants: tuple[relay.Grant, ...]):
    if (
        workspace.devcontainer is None
        and (workspace.project / devcontainer.CONFIG).exists()
    ):
        workspace.devcontainer = devcontainer.plan(workspace)
    return workspace.session(allowed=set(), tcp=grants)


def main(kind: str = "dedicated", profile: str = "default", base: str = "."):
    assert podman("info", "--format", "{{.Host.Security.Rootless}}") == "true"
    ip = lan_address()
    telnet = Fixture(ip)
    ssh = Fixture(ip, b"SSH-2.0-t3pod_fixture\r\n")
    later = Fixture(ip)
    real = socket.getaddrinfo

    def resolve(host: str, *args: Any, **kwargs: Any):
        if host == NAME:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))]
        return real(host, *args, **kwargs)

    results: list[str] = []

    def check(name: str, ok: bool, detail: object = ""):
        results.append(f"{'PASS' if ok else 'FAIL'} {kind} {profile}: {name}")
        print(results[-1], detail if not ok else "", flush=True)

    try:
        relay.parse(f"{ip}:{telnet.port}")
        check("own address refused", False)
    except ValueError as error:
        check("own address refused", "own address" in str(error), error)
    # From here the workstation's LAN address stands in for a device.
    own: list[relay.ipaddress.IPv4Network] = []
    with (
        patch.object(relay, "own_addresses", return_value=own),
        patch.object(relay.socket, "getaddrinfo", side_effect=resolve),
        disposable(kind, profile == "strict", Path(base).resolve()) as workspace,
    ):
        grant = relay.parse(f"{NAME}:{telnet.port},{ssh.port}")
        with launch(workspace, (grant,)) as (cid, _, _):
            if workspace.devcontainer:
                subprocess.run(
                    workspace.devcontainer.exec(
                        "sh",
                        "-ec",
                        "test -f ~/.agents/skills/verify-sandbox/SKILL.md && "
                        "test -f ~/.claude/skills/verify-sandbox/SKILL.md && "
                        "verify-sandbox",
                    ),
                    check=True,
                )
                check(
                    "host verification",
                    cli.main(["verify", "--project", str(workspace.project)]) == 0,
                )
            folder = workspace.state / cid
            check(
                "launch grant listed",
                relay.request(folder, "list")
                == f"TCP grants: {NAME}:{min(telnet.port, ssh.port)},"
                f"{max(telnet.port, ssh.port)} ({ip})",
            )
            hosts = run(cid, f"getent hosts {NAME}")
            check("host name in /etc/hosts", hosts.split() == [ip, NAME], hosts)
            check("telnet-like by name", reach(cid, NAME, telnet.port) == "echo:hello")
            check("telnet-like by IP", reach(cid, ip, telnet.port) == "echo:hello")
            banner = reach(cid, NAME, ssh.port)
            check("ssh-like banner", banner.startswith("SSH-2.0-t3pod_fixture"), banner)
            if kind == "devcontainer":
                out = run(
                    cid,
                    f"timeout 10 ssh -vv -o BatchMode=yes -p {ssh.port} {NAME} true "
                    "2>&1 || true",
                )
                check("real ssh client", "remote software version t3pod_fixture" in out)
                out = run(
                    cid,
                    f"(echo hi; sleep 2) | timeout 5 telnet {ip} {telnet.port} || true",
                )
                check("real telnet client", "echo:hi" in out, out)
                out = run(
                    cid, f"echo nc | timeout 5 nc -w 3 {NAME} {telnet.port} || true"
                )
                check("real nc client", out == "echo:nc", out)
            before = later.accepted
            check(
                "ungranted port refused",
                "refused" in reach(cid, ip, later.port).lower()
                and later.accepted == before,
            )
            other = str(relay.ipaddress.IPv4Address(ip) + 1)
            out = reach(cid, other, telnet.port).lower()
            check("ungranted address has no route", "unreachable" in out, out)
            caps = run(cid, "grep CapEff /proc/self/status").split()[1]
            check("no CAP_NET_ADMIN in the pod", not int(caps, 16) >> 12 & 1, caps)
            live = f"{ip}:{later.port}"
            relay.request(folder, "grant " + live)
            check("live grant", reach(cid, ip, later.port) == "echo:hello")
            # An open connection, closed by revoking its grant.
            session = subprocess.Popen(
                [
                    *("podman", "exec", "-i", cid, "bash", "-c"),
                    f"exec 3<>/dev/tcp/{ip}/{later.port}; echo open >&3; "
                    'IFS= read -r line <&3; echo "$line"; '
                    "if IFS= read -r -t 20 line <&3; then echo data; "
                    "else echo closed; fi",
                ],
                stdout=subprocess.PIPE,
                text=True,
            )
            assert session.stdout
            first = session.stdout.readline().strip()
            relay.request(folder, "revoke " + live)
            closed = session.stdout.readline().strip()
            session.wait(30)
            check(
                "revoke closes open connection",
                (first, closed) == ("echo:open", "closed"),
                (first, closed),
            )
            check(
                "revoked port refused", "refused" in reach(cid, ip, later.port).lower()
            )
            relay.request(folder, f"revoke {NAME}:{telnet.port},{ssh.port}")
            out = run(cid, f"getent hosts {NAME} || echo gone")
            check("revoke removes host name", out == "gone", out)
            out = reach(cid, ip, telnet.port).lower()
            check("revoked address has no route", "unreachable" in out, out)
            try:
                relay.request(folder, "grant 8.8.8.8:443")
                check("public address refused", False)
            except ValueError as error:
                check("public address refused", "private" in str(error), error)
            # A range around the host is granted, but not the host itself.
            own.append(relay.ipaddress.IPv4Network(ip))
            net = relay.ipaddress.IPv4Network(ip + "/24", strict=False)
            relay.request(folder, f"grant {net}:{telnet.port}")
            time.sleep(relay.OWN_TTL + 0.5)
            before = telnet.accepted
            out = reach(cid, ip, telnet.port)
            check(
                "own address in granted range refused per connection",
                out == "EOF" and telnet.accepted == before,
                out,
            )
            own.clear()
            time.sleep(relay.OWN_TTL + 0.5)
            check("rest of range reached", reach(cid, ip, telnet.port) == "echo:hello")
            # More connections at once than the relay serves.
            out = run(
                cid,
                f"""python3 - <<'EOF'
import socket
conns = [socket.create_connection(("{ip}", {telnet.port}), 5) for _ in range(100)]
for c in conns:
    c.sendall(b"x")
served = 0
for c in conns:
    try:
        served += c.recv(16) == b"echo:x"
    except OSError:
        pass
print(served)
EOF""",
            )
            check("at most 64 connections at once", out == "64", out)
            time.sleep(1)
            check("served again after", reach(cid, ip, telnet.port) == "echo:hello")
            relay.request(folder, f"revoke {net}:{telnet.port}")
            if profile == "default":
                # The agent can corrupt the hosts file and take its permissions.
                run(cid, "printf '\\377\\n' >> /etc/hosts; chmod 000 /etc/hosts")
                reply = relay.request(folder, f"grant {NAME}")
                hosts = run(cid, f"getent hosts {NAME} || true")
                check(
                    "corrupted /etc/hosts still updated",
                    "warning" not in reply and hosts.split() == [ip, NAME],
                    (reply, hosts),
                )
                relay.request(folder, f"revoke {NAME}")
        if profile == "default":
            # The kept container restarts in a new network namespace.
            with launch(workspace, (grant,)) as (again, _, _):
                check("container reused", again == cid)
                check(
                    "reused: rules re-applied",
                    reach(again, NAME, telnet.port) == "echo:hello",
                )
            with launch(workspace, ()) as (again, _, _):
                hosts = run(again, f"getent hosts {NAME} || echo gone")
                check("reused without grants: no name", hosts == "gone", hosts)
                out = reach(again, ip, telnet.port).lower()
                check("reused without grants: no route", "unreachable" in out, out)
    if any(r.startswith("FAIL") for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main(*sys.argv[1:])
