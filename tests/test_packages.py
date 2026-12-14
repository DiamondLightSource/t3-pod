import re
import socket
from pathlib import Path
from typing import BinaryIO
from unittest.mock import patch

import pytest

from t3_pod import cli, runtime
from t3_pod.packages import install


@pytest.mark.parametrize("name", ["-o", "tree-", "tree=1", "./tree", "tree;id", "apt"])
def test_reject_package(name: str):
    with pytest.raises(SystemExit):
        cli.main(["install", name])


def test_opt_in(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    with patch.object(runtime, "STATE", tmp_path / "state"):
        workspace = runtime.Workspace(project)
        with pytest.raises(ValueError, match="HTTPS"):
            with workspace.session({"archive.ubuntu.com"}, live_tools=True):
                pytest.fail("should not launch")
        with patch.object(workspace, "current", return_value="a" * 64):
            with pytest.raises(ValueError, match="live-tools"):
                install(workspace, "tree")
            with pytest.raises(ValueError, match="Unsupported"):
                install(workspace, "../tree")


def test_download_helper(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    with patch.object(runtime, "STATE", tmp_path / "state"):
        workspace = runtime.Workspace(project)
    session = workspace.state / ("a" * 64)
    session.mkdir()
    tools = session / "tools"
    tools.mkdir()
    (session / "live").write_text(f"fixture-image\n{tools}\n")

    def download(args: list[str], *, stdout: BinaryIO, check: bool):
        assert check
        assert args[:2] == ["podman", "run"]
        assert {
            "--network=none",
            "--user=1000:1000",
            "--cap-drop=all",
            "--security-opt=no-new-privileges",
            "--read-only",
            "--http-proxy=false",
        }.issubset(args)
        assert args.count("--mount") == 1
        mount = args[args.index("--mount") + 1]
        assert re.fullmatch(
            r"type=bind,src=/tmp/[^,]+,dst=/broker,ro,bind-nonrecursive", mount
        )
        assert not any(arg.startswith(("--mount=", "--volume", "-v")) for arg in args)
        start = args.index("--entrypoint=/usr/bin/env")
        assert args[start + 1 : start + 5] == [
            "fixture-image",
            "-i",
            "HOME=/tmp",
            "PATH=/usr/bin:/bin",
        ]
        folder = Path(mount.split(",")[1].removeprefix("src="))
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(3)
            client.connect(str(folder / "proxy"))
            client.sendall(b"CONNECT example.org:443 HTTP/1.1\r\n\r\n")
            assert b"403" in client.recv(128)
        stdout.write(b"synthetic tool")
        stdout.flush()

    with (
        patch.object(workspace, "current", return_value=session.name),
        patch("t3_pod.packages.subprocess.run", side_effect=download),
        patch("t3_pod.proxy.resolve", return_value=None) as resolve,
    ):
        install(workspace, "tree")
        resolve.assert_not_called()
    assert runtime.ARCHIVES == {"archive.ubuntu.com", "security.ubuntu.com"}
    assert (tools / "tree").read_bytes() == b"synthetic tool"
