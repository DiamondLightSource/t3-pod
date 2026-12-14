import json
from pathlib import Path
from unittest.mock import patch

import pytest

from t3_pod import cli, development, runtime

BASE = runtime.IMAGE
CONFIG = {"build": {"dockerfile": "../Dockerfile", "target": "developer"}}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "project"
    (folder / ".devcontainer").mkdir(parents=True)
    (folder / ".devcontainer/t3-pod.json").write_text(json.dumps(CONFIG))
    (folder / "Dockerfile").write_text(
        f"# fixture\nFROM {BASE} AS developer\n"
        "RUN python3 --version && \\\n git --version\n"
    )
    return folder


@pytest.mark.parametrize(
    "setting",
    [
        "postCreateCommand",
        "initializeCommand",
        "runArgs",
        "mounts",
        "workspaceMount",
        "privileged",
        "features",
        "remoteEnv",
    ],
)
def test_reject_editor_config(project: Path, setting: str):
    (project / ".devcontainer/t3-pod.json").write_text(
        json.dumps({**CONFIG, setting: ["--net=host", "--device=/dev/net/tun"]})
    )
    with pytest.raises(ValueError, match="Remove hooks"):
        development.developer_stage(project)


@pytest.mark.parametrize(
    "instruction",
    [
        "COPY . /tmp",
        "RUN --network=host true",
        "RUN --mount=type=ssh true",
        "RUN --device=x true",
        "VOLUME /cache",
        "FROM other",
        "ONBUILD RUN true",
    ],
)
def test_reject_instruction(project: Path, instruction: str):
    (project / "Dockerfile").write_text(f"FROM {BASE} AS developer\n{instruction}")
    with pytest.raises(ValueError, match="simple shell"):
        development.developer_stage(project)


def test_reject_symlink(project: Path):
    recipe = project / "Dockerfile"
    recipe.unlink()
    recipe.symlink_to(project / ".devcontainer/t3-pod.json")
    with pytest.raises(ValueError, match="unlinked"):
        development.developer_stage(project)


def test_review_and_build(project: Path):
    (project / ".env").write_text("fixture")
    with patch.object(runtime, "STATE", project.parent / "state"):
        workspace = runtime.Workspace(project)
    assert workspace.image == runtime.IMAGE

    def inspect(args: list[str]) -> int:
        assert args[:-1] == [
            "podman",
            "build",
            "--pull=never",
            "--http-proxy=false",
            "--network=none",
            "--no-cache",
            "-t",
            workspace.development_image,
        ]
        context = Path(args[-1])
        assert not (context / ".env").exists()
        assert not (context / "Dockerfile").exists()
        recipe = (context / "Containerfile").read_text()
        assert "FROM pinned AS developer" in recipe
        assert "git --version" in recipe
        assert set(context.iterdir()) == {context / "Containerfile"}
        assert "USER 1000:1000" in recipe
        assert "/usr/local/bin/start" in recipe
        return 0

    with (
        patch.object(development, "podman", return_value="pinned") as lookup,
        patch.object(development.subprocess, "call", side_effect=inspect) as call,
    ):
        with pytest.raises(ValueError, match="--trust-stage") as error:
            development.build(workspace, None)
        digest = str(error.value).split()[-1]
        lookup.return_value = "changed"
        with pytest.raises(ValueError):
            development.build(workspace, digest)
        lookup.return_value = "pinned"
        call.assert_not_called()
        assert development.build(workspace, digest) == 0
        (project / "Dockerfile").write_text(f"FROM {BASE} AS developer\nRUN true")
        with pytest.raises(ValueError):
            development.build(workspace, digest)
        call.assert_called_once()


@pytest.mark.parametrize(
    "args",
    [
        ["shell", "--build-network"],
        ["build", "--devcontainer", "--build-network"],
        ["build", "--devcontainer", "--allow", "example.org"],
        ["verify", "--devcontainer"],
    ],
)
def test_build_options(args: list[str]):
    with pytest.raises(SystemExit):
        cli.main(args)


def test_launch_uses_only_prebuilt_image(project: Path):
    (project / "Dockerfile").unlink()
    profile = project.parent / ".config/terminal-config"
    profile.mkdir(parents=True)
    env = profile / ".env"
    env.write_text("FIXTURE=1")
    with (
        patch.object(Path, "home", return_value=project.parent),
        patch.object(runtime, "STATE", project.parent / "state"),
        patch.object(cli, "podman", return_value="true"),
        patch.object(cli, "launch", return_value=0) as launch,
    ):
        args = ["shell", "--project", str(project), "-y"]
        assert cli.main([*args, "--devcontainer"]) == 0
        workspace = launch.call_args.args[0]
        assert workspace.image == workspace.development_image != runtime.IMAGE
        assert launch.call_args.args[-2:] == (profile, env)
        assert cli.main(args) == 0
        assert launch.call_args.args[0].image == runtime.IMAGE


def test_preprovisioned_base(project: Path):
    config = project / ".devcontainer/t3-pod.json"
    config.write_text(
        json.dumps(
            {"build": {"dockerfile": "Dockerfile.t3-pod", "target": "developer"}}
        )
    )
    (config.parent / "Dockerfile.t3-pod").write_text(
        "FROM localhost/t3-pod-base:ibek AS developer\nRUN dot -V"
    )
    with (
        patch.object(runtime, "STATE", project.parent / "state"),
        patch.object(development, "podman") as lookup,
        patch.object(development.subprocess, "call") as call,
    ):
        workspace = runtime.Workspace(project)
        lookup.side_effect = ["pinned", '["dedicated"]', '["unrelated"]']
        with pytest.raises(ValueError, match="Rebuild"):
            development.build(workspace, None)
        lookup.side_effect = ["pinned", '["dedicated"]', '["dedicated","graphviz"]']
        with pytest.raises(ValueError, match="--trust-stage"):
            development.build(workspace, None)
        call.assert_not_called()


def test_reject_remote_base(project: Path):
    (project / "Dockerfile").write_text(
        "FROM ghcr.io/diamondlightsource/ubuntu-devcontainer:resolute AS developer"
    )
    with pytest.raises(ValueError, match="offline"):
        development.developer_stage(project)
