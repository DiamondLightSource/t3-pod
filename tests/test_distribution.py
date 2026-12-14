import json
from unittest.mock import call, patch

import pytest

from t3_pod import runtime


def inspection(version: str | None) -> str:
    labels = {runtime.VERSION_LABEL: version} if version else None
    return json.dumps([{"Id": "verified-id", "Labels": labels}])


def test_pull_selects_only_verified_image():
    with (
        patch.object(runtime, "__version__", "1.2.3"),
        patch.object(runtime, "IMAGE", "localhost/t3-pod:1.2.3"),
        patch.object(
            runtime, "podman", side_effect=["id", inspection("1.2.3"), ""]
        ) as run,
    ):
        runtime.pull_image()
        assert run.call_args_list == [
            call("pull", "--quiet", "ghcr.io/diamondlightsource/t3-pod:1.2.3"),
            call("image", "inspect", "id"),
            call("tag", "verified-id", "localhost/t3-pod:1.2.3"),
        ]


@pytest.mark.parametrize("version", [None, "1.2.2"])
def test_invalid_pull_preserves_local_image(version: str | None):
    with (
        patch.object(runtime, "__version__", "1.2.3"),
        patch.object(runtime, "podman", side_effect=["id", inspection(version)]) as run,
        pytest.raises(ValueError, match="t3-pod build"),
    ):
        runtime.pull_image()
    assert run.call_count == 2


@pytest.mark.parametrize("version", ["0+checkout", "1.0.dev1", "1.0+local"])
def test_development_build_is_local_only(version: str):
    with (
        patch.object(runtime, "__version__", version),
        patch.object(runtime, "podman") as run,
        pytest.raises(ValueError, match="t3-pod build"),
    ):
        runtime.pull_image()
    run.assert_not_called()


def test_recheck_local_label_before_create():
    with (
        patch.object(runtime, "podman", return_value=inspection(None)) as run,
        pytest.raises(ValueError, match="t3-pod build"),
    ):
        runtime.workspace_image()
    run.assert_called_once_with("image", "inspect", runtime.IMAGE)
