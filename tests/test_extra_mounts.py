import json
import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from t3_pod import cli, runtime
from t3_pod.runtime import Workspace, extra_mounts, podman

from .test_runtime import config


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    store = {k: str(tmp_path / k) for k in ("graphRoot", "runRoot", "volumePath")}

    def info(*args: str) -> str:
        return json.dumps(store)

    monkeypatch.setattr(runtime, "podman", info)
    monkeypatch.setattr(runtime, "STATE", tmp_path / "state")


def test_confirmation(
    tmp_path: Path,
    storage: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    monkeypatch.chdir(tmp_path)
    for name in ("repo", "input data", "more", "output"):
        Path(name).mkdir()
    with (
        patch.object(cli, "podman", return_value="true"),
        patch("builtins.input", return_value="n"),
        patch.object(cli, "workspace_image"),
        patch.object(cli, "launch") as launch,
    ):
        assert (
            cli.main(
                [
                    "shell",
                    "--isolated",
                    "--project",
                    "repo",
                    "--mount",
                    "input data",
                    "--mount",
                    "more",
                    "--mount-rw",
                    "output",
                ]
            )
            == 1
        )
        launch.assert_not_called()
    output = capsys.readouterr().out
    for name in ("input data", "more", "output"):
        mode = "read/write" if name == "output" else "read-only"
        assert f"'{tmp_path / name}' -> '/mnt/{name}' ({mode})" in output
    with pytest.raises(SystemExit):
        cli.main(["verify", "--mount", "more"])
    with pytest.raises(SystemExit):
        cli.main(["shell", "--mount-r", "output"])
    with pytest.raises(SystemExit):
        cli.main(["shell", "--mount-rw", ""])


def test_rejected(tmp_path: Path, storage: None):
    data = tmp_path / "data"
    data.mkdir()
    child = data / "child"
    child.touch()
    alias = tmp_path / "alias"
    alias.symlink_to(data)
    other = tmp_path / "other"
    other.mkdir()
    (other / "child").touch()
    project = tmp_path / "project"
    profile = tmp_path / "profile"
    env = tmp_path / "env"
    for name in ("project", "profile", "state", "graphRoot", "runRoot", "volumePath"):
        (tmp_path / name).mkdir()
    env.touch()
    for paths in (
        (data, data),
        (data, child),
        (child, data),
        (child, other / "child"),
        (alias,),
        (alias / "child",),
        (project,),
        (profile,),
        (env,),
        (tmp_path,),
        (runtime.STATE,),
        (tmp_path / "graphRoot",),
        (runtime.ROOT / "t3_pod/cli.py",),
        (runtime.ROOT.parent / "t3-pod",),
    ):
        with pytest.raises(ValueError):
            extra_mounts(
                tuple((path, i == 0) for i, path in enumerate(paths)),
                project,
                profile,
                env,
            )
    with pytest.raises(FileNotFoundError):
        extra_mounts(((tmp_path / "missing", False),), project, None, None)
    os.mkfifo(data / "pipe")
    for path in (data, data / "pipe"):
        with pytest.raises(ValueError):
            extra_mounts(((path, False),), project, None, None)


def test_exact_mounts():
    info = config()
    mounts = [(Path("/fixture"), "/mnt/fixture", False)]
    info["Mounts"].append(
        {
            "Type": "bind",
            "Source": "/fixture",
            "Destination": "/mnt/fixture",
            "RW": False,
        }
    )
    runtime.validate(info, Path("/repo"), Path("/bridge"), "threads", "pinned", mounts)
    for key, value in (("RW", True), ("Source", "/wrong"), ("Destination", "/wrong")):
        with patch.dict(info["Mounts"][-1], {key: value}), pytest.raises(ValueError):
            runtime.validate(
                info, Path("/repo"), Path("/bridge"), "threads", "pinned", mounts
            )


@pytest.mark.skipif(
    os.getenv("T3_POD_TEST_MOUNTS") != "1",
    reason="requires rootless Podman and built image",
)
def test_recreate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(runtime, "STATE", tmp_path / "state")
    project = tmp_path / "project"
    project.mkdir()
    workspace = Workspace(project)
    data = tmp_path / "input data"
    data.mkdir()
    (data / "file").write_text("fixture")
    output = tmp_path / "output"
    output.mkdir()
    src = tmp_path / "input"
    src.write_text("fixture")
    log = tmp_path / "result file"
    log.touch()
    mounts = ((data, False), (src, False), (output, True), (log, True))
    try:
        with workspace.session(allowed={"example.invalid"}, mounts=mounts) as (
            cid,
            _,
            _,
        ):
            podman(
                "exec",
                cid,
                "sh",
                "-ec",
                """
                grep -qx fixture '/mnt/input data/file'
                grep -qx fixture /mnt/input
                if touch '/mnt/input data/new'; then exit 1; fi
                if echo change >/mnt/input; then exit 1; fi
                echo ok >/mnt/output/new
                echo done >'/mnt/result file'
            """,
            )
        assert (output / "new").read_text() == "ok\n"
        assert log.read_text() == "done\n"
        with workspace.session(
            allowed={"example.invalid"}, mounts=((output, False),)
        ) as (cid, _, _):
            podman(
                "exec",
                cid,
                "sh",
                "-ec",
                """
                test ! -e /mnt/input
                test ! -e '/mnt/input data'
                test ! -e '/mnt/result file'
                grep -qx ok /mnt/output/new
                test ! -w /mnt/output
            """,
            )
    finally:
        if subprocess.call(["podman", "volume", "exists", workspace.volume]) == 0:
            podman("volume", "rm", workspace.volume)
