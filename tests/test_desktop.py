"""Run the desktop supervisor and brokers with a stand-in container and browser."""

import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from t3_pod import cli, control, github, relay, runtime, settings
from t3_pod.endpoint import Endpoint
from t3_pod.window import Confined

CID = "c" * 64


def desktop(project: Path, mode: str) -> int:
    runtime.STATE = project.parent / "state"
    space = runtime.Workspace(project)
    settings.save(space, settings.LaunchOptions(), [])
    options = settings.LaunchOptions(isolated=mode == "devcontainer")
    prepared = cli.Prepared(options, None, (), None, None, (), [], [])
    if mode == "devcontainer":
        prepared.profiles = ["readonly", "sandboxes"]
        space.devcontainer = MagicMock(
            home="/root", folder_in_pod=space.folder, terminal_config="/config"
        )
        space.devcontainer.container.return_value = contextlib.nullcontext(CID)

    def browser(confined: Confined, command: list[str], **kwargs: Any):
        pipe = kwargs["control"].keywords
        if mode in ("dedicated", "devcontainer"):
            assert '"fontSizeInterface": 19' in pipe["appearance"]
            assert command[-1].startswith(
                "--app=http://127.0.0.1:3773/pair?t3-pod-launch="
            )
            assert command[-1].endswith("#token=fixture")
            # Before Chrome acknowledges registration, even an early request
            # cannot reach the endpoint. Simulate a wait timeout without sleeping.
            with patch.object(Endpoint, "connect") as connect:
                with patch.object(pipe["installed"], "wait", return_value=False):
                    with pytest.raises(ConnectionRefusedError):
                        confined.routes[3773]()
                connect.assert_not_called()
                pipe["installed"].set()
                confined.routes[3773]()
                connect.assert_called_once_with()
        else:
            pipe["installed"].set()
        if mode == "failure":
            return 2
        (project / "supervisor").write_text(str(os.getsid(0)))
        if mode == "timeout":
            with patch.object(cli, "time") as clock:
                clock.monotonic.return_value = time.monotonic() + 31
                kwargs["until"]()
            raise AssertionError("unready browser accepted")
        assert not kwargs["until"]()
        for _ in range(500):
            if (project / "close").exists():
                return 3 if mode == "crash" else 0
            time.sleep(0.02)
        raise TimeoutError

    with (
        patch.object(github, "credential", return_value="fixture-secret"),
        patch.object(space, "container", return_value=contextlib.nullcontext(CID)),
        patch.object(space, "current", return_value=CID),
        patch.object(Endpoint, "state", return_value=b"started"),
        patch.object(cli.window, "check"),
        patch.object(cli.window, "find_browser", return_value="chromium"),
        patch.object(cli.window, "window_open", side_effect=[False, mode != "timeout"]),
        patch.object(cli.window.Confined, "run", browser),
        patch.object(
            cli, "browser_url", return_value="http://127.0.0.1:3773/pair#token=fixture"
        ),
        patch.object(cli, "keep", side_effect=AssertionError),
        patch.object(cli, "in_pod", side_effect=AssertionError),
    ):
        return cli.launch(space, prepared, True, None)


if __name__ == "__main__":
    sys.exit(desktop(Path(sys.argv[1]), sys.argv[2]))


@pytest.mark.parametrize(
    "mode", ["dedicated", "devcontainer", "failure", "crash", "timeout"]
)
def test_desktop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str):
    monkeypatch.setattr(runtime, "STATE", tmp_path / "state")
    project = tmp_path / "project"
    project.mkdir()
    space = runtime.Workspace(project)
    folder = space.state / CID
    config = tmp_path / ".config/t3-pod"
    config.mkdir(parents=True)
    (config / "appearance.toml").write_text("[defaults]\nfontSizeInterface = 19")
    with tempfile.TemporaryDirectory() as runtime_dir:
        # communicate() also waits for inherited output pipes to close.
        result = subprocess.run(
            [sys.executable, __file__, str(project), mode],
            capture_output=True,
            text=True,
            timeout=15,
            env={**os.environ, "XDG_RUNTIME_DIR": runtime_dir, "HOME": str(tmp_path)},
        )
        if mode in ("failure", "timeout"):
            assert result.returncode == 1
            if mode == "timeout":
                assert "Timed out waiting for the browser" in result.stderr
            else:
                assert "browser exited with status 2" in result.stderr
        else:
            assert result.returncode == 0, result.stderr
            grants = (
                "Granted readonly\nGranted sandboxes\n"
                if mode == "devcontainer"
                else ""
            )
            assert result.stdout.endswith(
                f"\n\n{grants}T3 is ready. Run t3-pod stop to end the session.\n"
            )
            assert int((project / "supervisor").read_text()) != os.getsid(0)
            assert (folder / "devcontainer").exists() == (mode == "devcontainer")
            with (
                patch.object(cli, "podman", return_value="true"),
                patch.object(runtime.Workspace, "current", return_value=CID),
                patch.object(github, "credential", return_value="fixture-secret"),
            ):
                assert (
                    cli.main(["gh-auth", "--project", str(project), "--grant", "edit"])
                    == 0
                )
            expected = (
                ["edit", "readonly", "sandboxes"]
                if mode == "devcontainer"
                else ["edit"]
            )
            assert github.active_profiles(folder) == expected
            assert control.command(folder, "set", []) == set()
            assert relay.request(folder, "list").startswith("TCP grants:")
            with contextlib.ExitStack() as window:
                if mode == "devcontainer":
                    with space.attached():
                        (project / "close").touch()
                        time.sleep(1.2)
                        assert control.command(folder, "list", []) == set()
                        window.enter_context(space.attached("windows"))
                    time.sleep(1.2)
                    assert control.command(folder, "list", []) == set()
                else:
                    (project / "close").touch()
            for _ in range(100):
                if not space.running():
                    break
                time.sleep(0.05)
        if mode not in ("failure", "timeout"):
            assert (settings.load(space) or {})["options"]["gh_auth"] == ["edit"]
        assert not space.running()
        if mode == "crash":
            assert (
                "browser exited with status 3"
                in (space.state / "desktop.log").read_text()
            )
        assert not folder.exists()
        assert not (Path(runtime_dir) / "t3-pod" / space.state.name).exists()


def test_attached_terminal_survives_inspect_timeouts():
    space = MagicMock()
    space.session.return_value = contextlib.nullcontext((CID, None, None))
    space.terminals.return_value = 1
    prepared = cli.Prepared(settings.LaunchOptions(), None, (), None, None, (), [], [])
    with (
        patch.object(
            Endpoint, "state", side_effect=[b"started", *([None] * 6), b""]
        ) as inspect,
        patch.object(cli, "open_window", return_value=0),
        patch.object(cli.time, "sleep"),
    ):
        assert cli.supervise(space, prepared, None, lambda: None) == 0
        assert inspect.call_count == 8


@pytest.mark.parametrize("before_setsid", [False, True])
def test_cancel_desktop_startup(tmp_path: Path, before_setsid: bool):
    with (
        patch.object(os, "fork", return_value=1234),
        patch.object(os, "read", side_effect=KeyboardInterrupt),
        patch.object(
            os, "killpg", side_effect=ProcessLookupError if before_setsid else None
        ) as group,
        patch.object(os, "kill") as child,
        patch.object(os, "waitpid") as wait,
        pytest.raises(KeyboardInterrupt),
    ):
        cli.desktop_session(tmp_path / "desktop.log", MagicMock())
    group.assert_called_once_with(1234, signal.SIGTERM)
    if before_setsid:
        child.assert_called_once_with(1234, signal.SIGTERM)
    else:
        child.assert_not_called()
    wait.assert_called_once_with(1234, 0)


def test_no_browser(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(runtime, "STATE", tmp_path / "state")
    project = tmp_path / "project"
    project.mkdir()
    space = runtime.Workspace(project)
    with (
        patch.object(space, "current", return_value=CID),
        patch.object(cli, "Endpoint"),
        patch.object(cli.window, "window_open", return_value=False),
        patch.object(cli.window, "find_browser", return_value=None),
        pytest.raises(ValueError, match="how-to/install-browser.html"),
    ):
        cli.open_window(space)
