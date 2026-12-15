import argparse
from pathlib import Path
from unittest.mock import patch

import pytest

from t3_pod import cli, settings
from t3_pod.runtime import Workspace
from t3_pod.settings import LaunchOptions, confirm, keep, resolve_launch

from .test_extra_mounts import storage  # noqa: F401  # pyright: ignore


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return tmp_path / "home"


def flags(**values: object) -> argparse.Namespace:
    return argparse.Namespace(**values)


def workspace(tmp_path: Path) -> Workspace:
    project = tmp_path / "project"
    project.mkdir(exist_ok=True)
    space = Workspace.__new__(Workspace)
    space.state = tmp_path / "state"
    space.state.mkdir(exist_ok=True)
    return space


def test_flags_replace_saved_options(tmp_path: Path, home: Path):
    space = workspace(tmp_path)
    given = resolve_launch(flags(mount=[Path("~/data")], strict=True), space)
    assert given == LaunchOptions(mount=[str(home / "data")], strict=True)
    assert not given.saved
    assert confirm(space, given, yes=True)
    again = resolve_launch(flags(mount=[], yes=True), space)
    assert again == given and again.saved
    # Any launch option replaces all the saved ones.
    other = resolve_launch(flags(allow=["PyPI.org"]), space)
    assert other == LaunchOptions(allow=["pypi.org"])


def test_host_defaults(tmp_path: Path, home: Path):
    space = workspace(tmp_path)
    config = home / ".config/t3-pod/config.toml"
    config.parent.mkdir(parents=True)
    config.write_text('allow = ["github.com"]\nallow-ip = ["10.0.0.1:22"]\n')
    options = resolve_launch(flags(allow=["pypi.org"], dedicated=True), space)
    assert options.allow == ["github.com", "pypi.org"]
    assert options.allow_ip == ["10.0.0.1:22"]
    assert options.devcontainer is False
    # Saved without the defaults, so a config change applies to every project.
    assert options.own == LaunchOptions(allow=["pypi.org"], devcontainer=False)
    config.write_text("strict = true\n")
    with pytest.raises(ValueError, match="'strict'"):
        resolve_launch(flags(), space)


def test_confirm_only_when_access_changes(
    tmp_path: Path, home: Path, capsys: pytest.CaptureFixture[str]
):
    space = workspace(tmp_path)
    with patch("builtins.input", return_value="n") as ask:
        assert not confirm(space, resolve_launch(flags(), space), yes=False)
        assert not (space.state / settings.RECORD).exists()
        ask.return_value = "y"
        assert confirm(space, resolve_launch(flags(), space), yes=False)
        assert ask.call_count == 2
        # Read-only changes keep the approval.
        assert confirm(space, resolve_launch(flags(mount=["/x"]), space), yes=False)
        assert ask.call_count == 2
        assert "Access as last approved" in capsys.readouterr().out
        wider = resolve_launch(flags(mount_rw=["/x"]), space)
        assert confirm(space, wider, yes=False)
        assert ask.call_count == 3
        assert "Access changed" in capsys.readouterr().out
    record = settings.load(space) or {}
    assert record["options"]["mount_rw"] == ["/x"]
    assert record["approved"] == [
        "HTTPS destinations: public IPv4 hosts",
        "Writable mount '/x'",
    ]


def test_keep_live_grants(tmp_path: Path, home: Path):
    space = workspace(tmp_path)
    options = resolve_launch(flags(allow=["pypi.org"]), space)
    assert confirm(space, options, yes=True)
    with (
        patch("sys.stdin.isatty", return_value=True),
        patch("builtins.input", return_value="y") as ask,
    ):
        keep(space, options, {"pypi.org"}, [], [])
        ask.assert_not_called()
        keep(space, options, {"pypi.org", "github.com"}, ["10.0.0.1:22"], ["edit"])
        ask.assert_called_once_with("Keep these for next time? [y/N] ")
    kept = resolve_launch(flags(), space)
    assert kept.allow == ["github.com", "pypi.org"]
    assert (kept.allow_ip, kept.gh_auth) == (["10.0.0.1:22"], ["edit"])
    # Approved when kept, so the next launch does not ask again.
    with patch("builtins.input") as ask:
        assert confirm(space, kept, yes=False)
        ask.assert_not_called()
    with (
        patch("sys.stdin.isatty", return_value=False),
        patch("builtins.input") as ask,
    ):
        keep(space, kept, None, [], [])
        ask.assert_not_called()


def test_plain_launch_reuses_saved_options(
    tmp_path: Path,
    storage: None,  # noqa: F811
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    monkeypatch.chdir(tmp_path)
    for name in ("repo", "data"):
        Path(name).mkdir()
    with (
        patch.object(cli, "podman", return_value="true"),
        patch("builtins.input", return_value="y") as ask,
        patch.object(cli, "workspace_image"),
        patch.object(cli, "launch", return_value=0) as launch,
    ):
        args = ["shell", "--project", "repo", "--isolated", "--dedicated"]
        assert cli.main([*args, "--mount", "data"]) == 0
        assert ask.call_count == 1
        mounts = launch.call_args.kwargs["mounts"]
        assert mounts == ((tmp_path / "data", False),)
        assert cli.main(["shell", "--project", "repo"]) == 0
        assert ask.call_count == 1
        assert launch.call_args.kwargs["mounts"] == mounts
        assert "saved launch options" in capsys.readouterr().out
        assert cli.main(["reset", "--project", "repo"]) == 0
        assert cli.main(["shell", "--project", "repo", "--isolated"]) == 0
        assert ask.call_count == 2
        assert launch.call_args.kwargs["mounts"] == ()
