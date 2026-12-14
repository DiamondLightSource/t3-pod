from pathlib import Path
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
