import json
from pathlib import Path
from typing import Any

import pytest

from t3_pod.cli import parse_allowed
from t3_pod.runtime import ROOT, STATE, check_project, validate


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
            "SecurityOpt": ["no-new-privileges"],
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
        "gh-auth",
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
