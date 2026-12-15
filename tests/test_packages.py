import contextlib
import json
import socket
from pathlib import Path
from typing import BinaryIO
from unittest.mock import patch

import pytest

from t3_pod import cli, control, proxy, relay, runtime
from t3_pod.packages import install

from .test_control import connect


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
            "--security-opt=label=disable",
            "--read-only",
            "--http-proxy=false",
        }.issubset(args)
        assert args.count("--mount") == 1
        mount = args[args.index("--mount") + 1]
        assert mount == (
            f"type=bind,src={session}/archive,dst=/archive.sock,ro,bind-nonrecursive"
        )
        assert not any(arg.startswith(("--mount=", "--volume", "-v")) for arg in args)
        start = args.index("--entrypoint=/usr/bin/env")
        assert args[start + 1 : start + 5] == [
            "fixture-image",
            "-i",
            "HOME=/tmp",
            "PATH=/usr/bin:/bin",
        ]
        with control.address(session, "archive") as address:
            connect(Path(address), "example.org", 403).close()
        stdout.write(b"synthetic tool")
        stdout.flush()
        if args[-1] == "hello":
            control.command(session, "set", [])

    policy = proxy.Policy(None)
    with (
        control.address(session) as address,
        control.Control(address, policy) as server,
        runtime.serving(server),
        runtime.archive_proxy(session, policy),
        patch.object(workspace, "current", return_value=session.name),
        patch("t3_pod.packages.subprocess.run", side_effect=download),
        patch("t3_pod.proxy.resolve", return_value=None) as resolve,
    ):
        install(workspace, "tree")
        resolve.assert_not_called()
        with pytest.raises(ValueError, match="HTTPS"):
            install(workspace, "hello")
        assert not (tools / "hello").exists()
        control.command(session, "set", ["archive.ubuntu.com"])
        with pytest.raises(ValueError, match="HTTPS"):
            install(workspace, "hello")
        assert not (tools / "hello").exists()
    assert runtime.ARCHIVES == {"archive.ubuntu.com", "security.ubuntu.com"}
    assert (tools / "tree").read_bytes() == b"synthetic tool"


def test_session_controls(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    cid = "b" * 64
    with patch.object(runtime, "STATE", tmp_path / "state"):
        workspace = runtime.Workspace(project)
    folder = workspace.state / cid
    with (
        patch.object(workspace, "container", return_value=contextlib.nullcontext(cid)),
        patch.object(runtime, "podman", return_value="fixture-image"),
        patch.object(relay.Endpoint, "state", return_value=b"fixture"),
        workspace.session(live_tools=True),
        control.address(folder, "archive") as path,
        socket.create_server(("127.0.0.1", 0)) as listener,
        patch.object(proxy, "resolve", return_value=listener.getsockname()) as dns,
    ):
        listener.settimeout(3)
        archive = Path(path)
        for host in ("example.org", "mirror.archive.ubuntu.com", "127.0.0.1"):
            connect(archive, host, 403).close()
        dns.assert_not_called()
        assert relay.request(folder, "list") == "TCP grants: none"
        with (
            connect(archive, "archive.ubuntu.com", 200) as client,
            listener.accept()[0] as upstream,
        ):
            upstream.settimeout(3)
            control.command(folder, "set", ["security.ubuntu.com"])
            assert upstream.recv(1) == client.recv(1) == b""
        connect(archive, "archive.ubuntu.com", 403).close()
        assert dns.call_count == 1
        assert relay.request(folder, "list") == "TCP grants: none"
        control.command(folder, "reset", [])
        connect(archive, "security.ubuntu.com", 200).close()
        listener.accept()[0].close()
    assert not folder.exists()


def test_live_cli_mounts(tmp_path: Path):
    project, first, second, output = [tmp_path / n for n in ("repo", "a", "b", "c")]
    for path in (project, first, second, output):
        path.mkdir()
    store = {key: str(tmp_path / key) for key in ("graphRoot", "runRoot", "volumePath")}
    with (
        patch.object(runtime, "STATE", tmp_path / "state"),
        patch.object(cli, "podman", return_value="true"),
        patch.object(runtime, "podman", return_value=json.dumps(store)),
        patch.object(cli, "launch", return_value=0) as launch,
    ):
        args = [
            "shell",
            "-y",
            "--isolated",
            "--project",
            str(project),
            "--mount",
            str(first),
            "--mount",
            str(second),
            "--mount-rw",
            str(output),
        ]
        assert cli.main(args) == 0
        assert launch.call_args.kwargs["live_tools"] is False
        assert cli.main([*args, "--live-tools"]) == 0
        assert launch.call_args.kwargs == {
            "mounts": ((first, False), (second, False), (output, True)),
            "live_tools": True,
        }
        with pytest.raises(SystemExit):
            cli.main(["install", "tree", "--live-tools"])


def test_image_path_and_architecture(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    with patch.object(runtime, "STATE", tmp_path / "state"):
        workspace = runtime.Workspace(project)
    tools = str(workspace.state / "tools")
    path = "PATH=/opt/t3:/opt/codex/bin:/usr/local/bin:/usr/bin:/bin"
    info = {"Architecture": "amd64", "Config": {"Env": [path]}}
    with (
        patch.object(runtime, "workspace_image", return_value="pinned"),
        patch.object(
            runtime, "podman", side_effect=[json.dumps([info]), OSError("fixture")]
        ) as run,
        pytest.raises(OSError, match="fixture"),
        workspace.container(tmp_path, None, None, None, (), tools),
    ):
        pytest.fail("unexpected launch")
    assert run.call_args_list[0].args == ("image", "inspect", "pinned")
    create = run.call_args.args
    assert create[0] == "create" and create[-1] == "pinned"
    assert path + ":/opt/live-bin" in create
    assert f"type=bind,src={tools},dst=/opt/live-bin,ro,bind-nonrecursive" in create
    for arch, env, error in (("arm64", [path], "amd64"), ("amd64", [], "PATH")):
        invalid = {"Architecture": arch, "Config": {"Env": env}}
        with (
            patch.object(runtime, "workspace_image", return_value="pinned"),
            patch.object(runtime, "podman", return_value=json.dumps([invalid])),
            pytest.raises(ValueError, match=error),
            workspace.container(tmp_path, None, None, None, (), tools),
        ):
            pytest.fail("unexpected launch")
