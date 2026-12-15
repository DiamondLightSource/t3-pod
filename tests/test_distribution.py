import json
import subprocess
from pathlib import Path
from unittest.mock import call, patch

import pytest

from t3_pod import __version__, cli, runtime


def inspection(version: str | None) -> str:
    labels = {runtime.VERSION_LABEL: version} if version else None
    return json.dumps([{"Id": "verified-id", "Labels": labels}])


MISSING = subprocess.CalledProcessError(1, ["podman", "image", "exists"])


@pytest.fixture(autouse=True)
def x86_64(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(runtime.platform, "machine", lambda: "x86_64")


def test_missing_release_image_is_pulled_and_verified(
    capsys: pytest.CaptureFixture[str],
):
    with (
        patch.object(runtime, "__version__", "1.2.3"),
        patch.object(runtime, "IMAGE", "localhost/t3-pod:1.2.3"),
        patch.object(
            runtime,
            "podman",
            side_effect=[MISSING, "progress\nid", inspection("1.2.3"), ""],
        ) as run,
    ):
        assert runtime.workspace_image() == "verified-id"
    assert run.call_args_list == [
        call("image", "exists", "localhost/t3-pod:1.2.3"),
        call("pull", "ghcr.io/diamondlightsource/t3-pod:1.2.3"),
        call("image", "inspect", "id"),
        call("tag", "verified-id", "localhost/t3-pod:1.2.3"),
    ]
    assert capsys.readouterr().out == (
        "Pulling the workspace image ghcr.io/diamondlightsource/t3-pod:1.2.3\n"
    )


def test_present_release_image_is_not_pulled():
    with (
        patch.object(runtime, "__version__", "1.2.3"),
        patch.object(runtime, "IMAGE", "localhost/t3-pod:1.2.3"),
        patch.object(runtime, "podman", side_effect=["", inspection("1.2.3")]) as run,
    ):
        assert runtime.workspace_image() == "verified-id"
    assert run.call_args_list == [
        call("image", "exists", "localhost/t3-pod:1.2.3"),
        call("image", "inspect", "localhost/t3-pod:1.2.3"),
    ]


def test_release_image_with_wrong_label_is_refused_not_pulled():
    with (
        patch.object(runtime, "__version__", "1.2.3"),
        patch.object(runtime, "podman", side_effect=["", inspection("1.2.2")]) as run,
        pytest.raises(ValueError, match="t3-pod build"),
    ):
        runtime.workspace_image()
    assert run.call_count == 2


def test_storage_error_is_not_taken_for_a_missing_image():
    error = subprocess.CalledProcessError(125, ["podman", "image", "exists"])
    with (
        patch.object(runtime, "__version__", "1.2.3"),
        patch.object(runtime, "podman", side_effect=[error, error]) as run,
        pytest.raises(ValueError, match="Cannot inspect .*t3-pod build"),
    ):
        runtime.workspace_image()
    assert run.call_args_list[1] == call("image", "inspect", runtime.IMAGE)


def test_arm64_release_builds_locally(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(runtime.platform, "machine", lambda: "aarch64")
    failure = subprocess.CalledProcessError(125, ["podman", "image", "inspect"])
    with (
        patch.object(runtime, "__version__", "1.2.3"),
        patch.object(runtime, "podman", side_effect=failure) as run,
        pytest.raises(ValueError, match="t3-pod build .*ARM64"),
    ):
        runtime.workspace_image()
    run.assert_called_once_with("image", "inspect", runtime.IMAGE)


@pytest.mark.parametrize("version", [None, "1.2.2"])
def test_invalid_pull_preserves_local_image(version: str | None):
    with (
        patch.object(runtime, "__version__", "1.2.3"),
        patch.object(
            runtime, "podman", side_effect=[MISSING, "id", inspection(version)]
        ) as run,
        pytest.raises(ValueError, match="t3-pod build"),
    ):
        runtime.workspace_image()
    assert run.call_count == 3


def test_failed_pull_suggests_local_build():
    failure = subprocess.CalledProcessError(125, ["podman", "pull"])
    with (
        patch.object(runtime, "__version__", "1.2.3"),
        patch.object(runtime, "podman", side_effect=[MISSING, failure]),
        pytest.raises(ValueError, match="Cannot pull .*t3-pod build") as error,
    ):
        runtime.workspace_image()
    assert error.value.__cause__ is failure


@pytest.mark.parametrize("version", ["0+checkout", "1.0.dev1", "1.0+local"])
def test_development_build_is_local_only(version: str):
    failure = subprocess.CalledProcessError(125, ["podman", "image", "inspect"])
    with (
        patch.object(runtime, "__version__", version),
        patch.object(runtime, "podman", side_effect=failure) as run,
        pytest.raises(ValueError, match="t3-pod build"),
    ):
        runtime.workspace_image()
    run.assert_called_once_with("image", "inspect", runtime.IMAGE)


def test_recheck_local_label_before_create():
    with (
        patch.object(runtime, "__version__", "1.0.dev1"),
        patch.object(runtime, "podman", return_value=inspection(None)) as run,
        pytest.raises(ValueError, match="t3-pod build"),
    ):
        runtime.workspace_image()
    run.assert_called_once_with("image", "inspect", runtime.IMAGE)


def test_build_command_labels_and_checks_installed_image():
    with (
        patch.object(cli, "podman", return_value="true"),
        patch.object(subprocess, "run") as build,
        patch.object(cli, "workspace_image") as verify,
    ):
        assert cli.main(["build"]) == 0
    build.assert_called_once_with(
        [
            "podman",
            "build",
            "--target",
            "runtime",
            "--build-arg",
            "IMAGE_DIR=.",
            "--label",
            f"{runtime.VERSION_LABEL}={__version__}",
            "-t",
            runtime.IMAGE,
            str(Path(cli.__file__).with_name("image")),
        ],
        check=True,
    )
    verify.assert_called_once_with()


def test_failed_inspection_suggests_local_build():
    failure = subprocess.CalledProcessError(125, ["podman", "image", "inspect"])
    with (
        patch.object(runtime, "__version__", "1.0.dev1"),
        patch.object(runtime, "podman", side_effect=failure),
        pytest.raises(ValueError, match="Cannot inspect .*t3-pod build") as error,
    ):
        runtime.workspace_image()
    assert error.value.__cause__ is failure
