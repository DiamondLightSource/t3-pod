"""Opt-in rootless Podman test. No provider homes or external destinations."""

import socket
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from t3_pod import relay, runtime
from t3_pod.runtime import Workspace, podman


def echo(listener: socket.socket):
    with listener.accept()[0] as peer:
        peer.settimeout(5)
        peer.sendall(peer.recv(64))


def main():
    assert podman("info", "--format", "{{.Host.Security.Rootless}}") == "true"
    with (
        tempfile.TemporaryDirectory(dir="/tmp") as tmp,
        patch.object(runtime, "STATE", Path(tmp) / "state"),
        socket.create_server(("127.0.0.1", 0)) as listener,
        patch.object(relay, "endpoint", return_value=listener.getsockname()),
    ):
        project = Path(tmp) / "project"
        project.mkdir()
        workspace = Workspace(project)
        try:
            with workspace.session(allowed=set()) as (cid, _):
                folder = workspace.state / cid
                assert relay.request(folder, "list") == "TCP grants: none"
                relay.request(folder, "grant 192.0.2.1:5000")
                listener.settimeout(10)
                threading.Thread(target=echo, args=(listener,), daemon=True).start()
                assert (
                    podman(
                        "exec",
                        cid,
                        "bash",
                        "-ec",
                        """
                    test ! -e /egress/control
                    test ! -e /egress/tcp-192.0.2.1-5001
                    test ! -e /egress/tcp-192.0.2.2-5000
                    socat TCP-LISTEN:9500,bind=127.0.0.1,reuseaddr,fork \
                        UNIX-CONNECT:/egress/tcp-192.0.2.1-5000 &
                    trap 'kill "$!"' EXIT
                    sleep 0.2
                    exec 3<>/dev/tcp/127.0.0.1/9500
                    echo fixture >&3
                    read -r -t 8 reply <&3
                    echo "$reply"
                """,
                    )
                    == "fixture"
                )
                relay.request(folder, "revoke 192.0.2.1:5000")
                podman("exec", cid, "test", "!", "-e", "/egress/tcp-192.0.2.1-5000")
                relay.request(folder, "grant 192.0.2.1:5000")
            with workspace.session(allowed=set()) as (cid, _):
                assert (
                    relay.request(workspace.state / cid, "list") == "TCP grants: none"
                )
                podman("exec", cid, "test", "!", "-e", "/egress/tcp-192.0.2.1-5000")
        finally:
            podman("volume", "rm", workspace.volume)


if __name__ == "__main__":
    main()
