import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from t3_pod import cli
from t3_pod.cli import parse_allowed
from t3_pod.runtime import (
    ROOT,
    STATE,
    check_project,
    profile_path,
    provider_mounts,
    validate,
)


def config() -> dict[str, Any]:
    return {
        "Image": "pinned",
        "Config": {"User": "1000:1000"},
        "EffectiveCaps": None,
        "BoundingCaps": None,
        "HostConfig": {
            "NetworkMode": "none",
            "ReadonlyRootfs": True,
            "PidMode": "private",
            "IpcMode": "private",
            "Privileged": False,
            "Devices": [],
            "CapAdd": [],
            "SecurityOpt": ["no-new-privileges", "label=disable"],
        },
        "Mounts": [
            {
                "Destination": "/workspace",
                "Type": "bind",
                "Source": "/repo",
                "RW": True,
            },
            {
                "Destination": "/egress",
                "Type": "bind",
                "Source": "/bridge",
                "RW": False,
            },
            {
                "Destination": "/root/.t3",
                "Type": "volume",
                "Name": "threads",
                "RW": True,
            },
        ],
    }


def inspect_container(info: dict[str, Any]) -> None:
    validate(info, Path("/repo"), Path("/bridge"), "threads", "pinned")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("NetworkMode", "host"),
        ("Privileged", True),
        ("SecurityOpt", []),
        ("PidMode", "host"),
        ("IpcMode", "host"),
        ("CapAdd", ["CAP_SYS_ADMIN"]),
        ("Devices", ["device"]),
        ("ReadonlyRootfs", False),
    ],
)
def test_inspection(key: str, value: object):
    info = config()
    inspect_container(info)
    info["HostConfig"][key] = value
    with pytest.raises(ValueError):
        inspect_container(info)


def test_reject_root():
    info = config()
    info["Config"]["User"] = "0:0"
    with pytest.raises(ValueError):
        inspect_container(info)


def test_mounts():
    for key, value in (("RW", True), ("Source", "/other")):
        info = config()
        info["Mounts"][1][key] = value
        with pytest.raises(ValueError):
            inspect_container(info)
    info = config()
    info["Mounts"].append(info["Mounts"][0])
    with pytest.raises(ValueError):
        inspect_container(info)


def test_project(tmp_path: Path):
    check_project(tmp_path)
    for path in (ROOT, ROOT.parent, Path.home(), STATE, Path("/")):
        with pytest.raises(ValueError):
            check_project(path)


def test_allowlist():
    assert parse_allowed(None) is None
    assert parse_allowed(["GitHub.COM", "*.example.org"]) == {
        "github.com",
        "*.example.org",
    }
    for rule in ("*", "localhost", "https://example.org", "a.lan", "10.0.0.1"):
        with pytest.raises(ValueError):
            parse_allowed([rule])


def test_installed_image():
    image = ROOT / "t3_pod" / "image"
    for name in (
        "Containerfile",
        "install-tools",
        "gh-auth",
        "gh-auth.md",
        "verify-sandbox",
        "start",
        "policy.json",
        "SKILL.md",
    ):
        assert (image / name).is_file()
    policy = json.loads((image / "policy.json").read_text())
    assert set(policy["limits"]["providers"]["allowedDrivers"]) == {
        "codex",
        "claudeAgent",
    }


def test_profile_selection(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    with (
        patch.object(Path, "home", return_value=tmp_path),
        patch.object(cli, "podman", return_value="true"),
        patch.object(cli, "Workspace"),
        patch.object(cli, "launch", return_value=0) as launch,
    ):

        def run(*args: str):
            assert (
                cli.main(
                    ["shell", "--project", str(project), "-y", "--dedicated", *args]
                )
                == 0
            )
            return launch.call_args.args[-2:]

        default = tmp_path / ".config/terminal-config"
        assert run() == (default, None)
        assert not default.exists()
        default.mkdir(parents=True)
        env = default / ".env"
        env.write_text("EXAMPLE=fixture")
        assert run() == (default, env)
        assert run("--no-env-file") == (default, None)
        assert run("--isolated") == (None, None)
        assert run("--config-profile", "work") == (
            tmp_path / ".config/t3-pod/profiles/work",
            None,
        )
        named = tmp_path / ".config/t3-pod/profiles/work"
        named.mkdir(parents=True)
        (named / ".env").write_text("EXAMPLE=named")
        assert run("--config-profile", "work") == (named, named / ".env")
        assert run("--config-profile", "work", "--no-env-file") == (named, None)
        override = tmp_path / ".env"
        override.write_text("EXAMPLE=override")
        assert run("--env-file", str(override)) == (default, override)
        assert run("--isolated", "--env-file", str(override)) == (None, override)
        assert run("--config-profile", "work", "--env-file", str(override)) == (
            named,
            override,
        )


def test_provider_mounts(tmp_path: Path):
    profile = tmp_path / "profile"
    project = tmp_path / "project"
    assert provider_mounts(None, project) == []
    mounts = provider_mounts(profile, project)
    assert {dest for _, dest, _ in mounts} == {
        "/root/.codex",
        "/root/.claude",
        "/root/.claude.json",
    }
    assert not (profile / ".env").exists()
    env = profile / ".env"
    env.write_text("FIXTURE=1")
    mounts = provider_mounts(profile, project, env)
    assert (env, "/user-terminal-config/.env", False) in mounts
    info = config()
    for src, dest, rw in mounts:
        info["Mounts"].append(
            {"Destination": dest, "Source": str(src), "Type": "bind", "RW": rw}
        )
    validate(info, Path("/repo"), Path("/bridge"), "threads", "pinned", mounts)
    info["Mounts"][3]["RW"] = True
    with pytest.raises(ValueError):
        validate(info, Path("/repo"), Path("/bridge"), "threads", "pinned", mounts)
    with pytest.raises(ValueError):
        provider_mounts(profile, tmp_path)
    with pytest.raises(ValueError):
        profile_path("../other")
    (profile / ".codex").rmdir()
    (profile / ".codex").symlink_to(tmp_path)
    with pytest.raises(ValueError):
        provider_mounts(profile, project)


def test_concurrent_profile_creation(tmp_path: Path):
    from concurrent.futures import ThreadPoolExecutor

    profile = tmp_path / "shared"

    def initialize(i: int):
        return provider_mounts(profile, tmp_path / str(i))

    with ThreadPoolExecutor(4) as pool:
        mounts = list(pool.map(initialize, range(8)))
    assert all(m == mounts[0] for m in mounts)
    settings = profile / ".claude.json"
    assert json.loads(settings.read_text()) == {}
    settings.unlink()
    settings.symlink_to(tmp_path / "external")
    with pytest.raises(ValueError, match="symlink"):
        provider_mounts(profile, tmp_path / "project")


def test_profile_path_resolves_linked_config(tmp_path: Path):
    (tmp_path / "network/.config/terminal-config").mkdir(parents=True)
    (tmp_path / "home").mkdir()
    (tmp_path / "home/.config").symlink_to(tmp_path / "network/.config")
    with patch.object(Path, "home", return_value=tmp_path / "home"):
        profile = profile_path(None)
    assert profile == tmp_path / "network/.config/terminal-config"
    (profile / ".env").write_text("EXAMPLE=fixture")
    provider_mounts(profile, tmp_path / "project", profile / ".env")


def test_profile_path_resolves_linked_profile(tmp_path: Path):
    (tmp_path / "scratch/terminal-config").mkdir(parents=True)
    (tmp_path / "home/.config/t3-pod/profiles").mkdir(parents=True)
    (tmp_path / "home/.config/terminal-config").symlink_to(
        tmp_path / "scratch/terminal-config"
    )
    (tmp_path / "scratch/work").mkdir()
    (tmp_path / "home/.config/t3-pod/profiles/work").symlink_to(
        tmp_path / "scratch/work"
    )
    with patch.object(Path, "home", return_value=tmp_path / "home"):
        profile = profile_path(None)
        assert profile_path("work") == tmp_path / "scratch/work"
    assert profile == tmp_path / "scratch/terminal-config"
    provider_mounts(profile, tmp_path / "project")
    (profile / ".claude").rmdir()
    (profile / ".claude").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(ValueError, match="symlink"):
        provider_mounts(profile, tmp_path / "project")
