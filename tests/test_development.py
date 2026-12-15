import json
from pathlib import Path
from unittest.mock import patch

import pytest

from t3_pod import cli, development, runtime

BASE = runtime.IMAGE
PIN = "a" * 64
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
            "--isolation=rootless",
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
        assert f"FROM {PIN} AS developer" in recipe
        assert f"\n{recipe}To trust" in str(error.value)
        assert "git --version" in recipe
        assert set(context.iterdir()) == {context / "Containerfile"}
        assert "USER 1000:1000" in recipe
        assert "/usr/local/bin/start" in recipe
        return 0

    with (
        patch.object(development, "check_base"),
        patch.object(development, "workspace_image", return_value=PIN) as lookup,
        patch.object(development.subprocess, "call", side_effect=inspect) as call,
    ):
        with pytest.raises(ValueError, match="--trust-stage") as error:
            development.build(workspace, None)
        digest = str(error.value).split()[-1]
        lookup.return_value = "b" * 64
        with pytest.raises(ValueError):
            development.build(workspace, digest)
        lookup.return_value = PIN
        call.assert_not_called()
        assert development.build(workspace, digest) == 0
        lookup.assert_called_with(workspace.development_image)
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
        patch.object(development, "check_base"),
        patch.object(development, "workspace_image", return_value=PIN),
        patch.object(development, "podman") as lookup,
        patch.object(development.subprocess, "call") as call,
    ):
        workspace = runtime.Workspace(project)
        lookup.side_effect = ['["dedicated"]', '["unrelated"]']
        with pytest.raises(ValueError, match="Rebuild"):
            development.build(workspace, None)
        lookup.side_effect = ['["dedicated"]', '["dedicated","graphviz"]']
        with pytest.raises(ValueError, match="--trust-stage"):
            development.build(workspace, None)
        call.assert_not_called()


def test_reject_remote_base(project: Path):
    (project / "Dockerfile").write_text(
        "FROM ghcr.io/diamondlightsource/ubuntu-devcontainer:resolute AS developer"
    )
    with pytest.raises(ValueError, match="offline"):
        development.developer_stage(project)


@pytest.mark.parametrize(
    "unsafe", ["\x1b[2J", "\r", "\b", "\t", "\x7f", "\u202e", "\u200b", "\u00a0"]
)
def test_reject_hidden_text(project: Path, unsafe: str):
    (project / "Dockerfile").write_text(
        f"FROM {BASE} AS developer\nRUN echo {unsafe}hidden"
    )
    with pytest.raises(ValueError, match="printable ASCII"):
        development.developer_stage(project)


@pytest.mark.parametrize("triggers", [None, []])
def test_verify_pinned_base(triggers: object):
    info = {"FromImageID": PIN, "Docker": {"config": {"OnBuild": triggers}}}
    with patch.object(
        development.subprocess, "check_output", return_value=json.dumps(info)
    ) as inspect:
        development.check_base(PIN)
        inspect.assert_called_once_with(["buildah", "inspect", "--type", "image", PIN])


@pytest.mark.parametrize(
    "info",
    [
        {
            "FromImageID": PIN,
            "Docker": {"config": {"OnBuild": ["ADD https://example.invalid/a /a"]}},
        },
        {"FromImageID": PIN, "Docker": {"config": {}}},
        {"FromImageID": PIN, "Docker": {"config": {"OnBuild": ""}}},
        {"FromImageID": "b" * 64, "Docker": {"config": {"OnBuild": None}}},
        {},
    ],
)
def test_fail_closed_base(project: Path, info: object):
    with (
        patch.object(runtime, "STATE", project.parent / "state"),
        patch.object(development, "workspace_image", return_value=PIN),
        patch.object(
            development.subprocess, "check_output", return_value=json.dumps(info)
        ),
        patch.object(development.subprocess, "call") as call,
        pytest.raises(ValueError, match="ONBUILD"),
    ):
        development.build(runtime.Workspace(project), None)
    call.assert_not_called()


@pytest.mark.parametrize("command", ["shell", "start"])
def test_no_live_tools(command: str, capsys: pytest.CaptureFixture[str]):
    with patch.object(cli, "podman") as run, pytest.raises(SystemExit):
        cli.main([command, "--devcontainer", "--live-tools"])
    assert "--live-tools requires the dedicated image" in capsys.readouterr().err
    run.assert_not_called()


def test_developer_session_guards(project: Path):
    with patch.object(runtime, "STATE", project.parent / "state"):
        workspace = runtime.Workspace(project)
    workspace.image = workspace.development_image
    assert workspace.image.endswith(":" + runtime.__version__.replace("+", "_"))
    with (
        pytest.raises(ValueError, match="dedicated"),
        workspace.session(live_tools=True),
    ):
        pytest.fail("launched developer image as a package helper")
    with (
        patch.object(runtime, "podman", return_value='[{"Labels":{}}]') as inspect,
        pytest.raises(ValueError, match="build --devcontainer"),
        workspace.container(project.parent, None, None, None, ()),
    ):
        pytest.fail("launched unlabelled developer image")
    inspect.assert_called_once_with("image", "inspect", workspace.image)


@pytest.mark.parametrize("bad", ["", "1234", "F" * 64, "x" * 64, PIN + "\n", "--help"])
def test_invalid_image_id(bad: str):
    with (
        patch.object(development.subprocess, "check_output") as inspect,
        pytest.raises(ValueError, match="full local image ID"),
    ):
        development.check_base(bad)
    inspect.assert_not_called()


@pytest.mark.parametrize(
    "config",
    [
        '{"build": {}, "build": {"dockerfile":"../Dockerfile","target":"developer"}}',
        '{"build":{"dockerfile":"../Dockerfile","target":"other","target":"developer"}}',
    ],
)
def test_duplicate_settings(project: Path, config: str):
    (project / ".devcontainer/t3-pod.json").write_text(config)
    with pytest.raises(ValueError, match="Duplicate devcontainer"):
        development.developer_stage(project)


def test_cli_build_requires_matching_base(
    project: Path, capsys: pytest.CaptureFixture[str]
):
    with (
        patch.object(runtime, "STATE", project.parent / "state"),
        patch.object(cli, "podman", return_value="true"),
        patch.object(runtime, "podman", return_value='[{"Labels":{}}]') as inspect,
        patch.object(development.subprocess, "call") as run,
    ):
        assert cli.main(["build", "--project", str(project), "--devcontainer"]) == 1
    assert "Expected workspace version" in capsys.readouterr().err
    inspect.assert_called_once_with("image", "inspect", runtime.IMAGE)
    run.assert_not_called()


def test_cli_build_forwards_review(project: Path):
    with (
        patch.object(runtime, "STATE", project.parent / "state"),
        patch.object(cli, "podman", return_value="true"),
        patch.object(development, "build", return_value=0) as build,
        patch.object(cli, "workspace_image") as dedicated,
    ):
        assert (
            cli.main(
                [
                    "build",
                    "--devcontainer",
                    "--project",
                    str(project),
                    "--trust-stage",
                    PIN,
                ]
            )
            == 0
        )
    build.assert_called_once()
    workspace, digest = build.call_args.args
    assert workspace.project == project
    assert digest == PIN
    dedicated.assert_not_called()
