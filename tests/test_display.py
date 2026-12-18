import contextlib
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from t3_pod import cli, display, runtime

CID = "c" * 64
PASSWORD = b"0f" * 32


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(runtime, "STATE", tmp_path / "state")
    (tmp_path / "project").mkdir()
    workspace = runtime.Workspace(tmp_path / "project")
    (workspace.state / CID).mkdir()
    monkeypatch.setattr(workspace, "current", lambda: CID)

    def which(name: str) -> str:
        return f"/usr/bin/{name}"

    monkeypatch.setattr(display.shutil, "which", which)
    monkeypatch.setattr(display, "free_port", lambda: 40000)
    return workspace


@pytest.fixture
def pod(monkeypatch: pytest.MonkeyPatch):
    """The pod's t3-display and the session's forward control."""
    calls: list[Any] = []

    def run(command: list[str], **_: object):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, PASSWORD)

    def request(folder: Path, command: str) -> str:
        assert folder.name == CID
        calls.append(command)
        return "Forwards: ..."

    monkeypatch.setattr(display.subprocess, "run", run)
    monkeypatch.setattr(display.subprocess, "Popen", popen(calls, PASSWORD))
    monkeypatch.setattr(display.relay, "request", request)
    return calls


def popen(calls: list[Any], output: bytes, close: bool = True):
    """A t3-display --password that writes output, then maybe closes."""

    class Popen:
        def __init__(self, command: list[str], **_: object):
            calls.append(command)
            read, write = os.pipe()
            os.set_blocking(write, False)
            with contextlib.suppress(BlockingIOError):
                os.write(write, output)
            self.write = write
            if close:
                os.close(write)
            self.stdout = os.fdopen(read, "rb")
            self.killed = False

        def kill(self):
            self.killed = True
            with contextlib.suppress(OSError):
                os.close(self.write)

        def wait(self):
            assert self.killed

    return Popen


def test_attach_command_locks_down_the_client():
    command = display.attach_command("xpra", 40000, Path("/tmp/pw"))
    assert command[:4] == [
        "xpra",
        "attach",
        "tcp://root@127.0.0.1:40000",
        "--challenge-handlers=file:filename=/tmp/pw",
    ]
    for flag in ("--mmap=no", "--clipboard=no", "--file-transfer=no"):
        assert flag in command
    for flag in ("--open-url=no", "--printing=no", "--notifications=no"):
        assert flag in command
    for flag in ("--speaker=disabled", "--microphone=disabled", "--webcam=no"):
        assert flag in command
    for flag in ("--reconnect=no", "--xsettings=no", "--system-tray=no", "--bell=no"):
        assert flag in command


def test_show_attaches_then_withdraws_the_forward(
    workspace: Any, pod: list[Any], monkeypatch: pytest.MonkeyPatch
):
    seen: list[Path] = []

    def call(command: list[str]) -> int:
        path = Path(command[3].split("filename=", 1)[1])
        assert path.read_bytes() == PASSWORD
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        seen.append(path)
        pod.append(command[:3])
        return 4

    monkeypatch.setattr(display, "run_client", call)
    assert display.show(workspace) == 4
    assert pod == [
        ["podman", "exec", CID, "t3-display"],
        ["podman", "exec", CID, "t3-display", "--password"],
        "forward 14500:40000",
        ["/usr/bin/xpra", "attach", "tcp://root@127.0.0.1:40000"],
        "unforward 14500:40000",
    ]
    assert not seen[0].exists()


def test_interrupted_client_still_cleans_up(
    workspace: Any, pod: list[Any], monkeypatch: pytest.MonkeyPatch
):
    seen: list[Path] = []

    def call(command: list[str]) -> int:
        seen.append(Path(command[3].split("filename=", 1)[1]))
        raise KeyboardInterrupt

    monkeypatch.setattr(display, "run_client", call)
    with pytest.raises(KeyboardInterrupt):
        display.show(workspace)
    assert pod[-1] == "unforward 14500:40000"
    assert not seen[0].exists()


def test_devcontainer_is_refused(workspace: Any, pod: list[Any]):
    (workspace.state / CID / "devcontainer").touch()
    with pytest.raises(ValueError, match="dedicated t3-pod image"):
        display.show(workspace)
    assert not pod


def test_host_needs_xpra(
    workspace: Any, pod: list[Any], monkeypatch: pytest.MonkeyPatch
):
    def missing(_: str) -> None:
        return None

    monkeypatch.setattr(display.shutil, "which", missing)
    with pytest.raises(ValueError, match="Install xpra on the host.*x11-apps"):
        display.show(workspace)
    assert not pod


def test_older_image_without_t3_display(monkeypatch: pytest.MonkeyPatch):
    def run(command: list[str], **_: object):
        raise subprocess.CalledProcessError(127, command)

    monkeypatch.setattr(display.subprocess, "run", run)
    with pytest.raises(ValueError, match="no t3-display"):
        display.start(CID)


def test_cli_runs_display_for_the_selected_pod(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(runtime, "STATE", tmp_path / "state")
    monkeypatch.delenv("CONTAINER_HOST", raising=False)
    monkeypatch.delenv("CONTAINER_CONNECTION", raising=False)

    def podman(*_: str) -> str:
        return "true"

    monkeypatch.setattr(cli, "podman", podman)
    (tmp_path / "project").mkdir()
    shown: list[Path] = []

    def show(workspace: runtime.Workspace) -> int:
        shown.append(workspace.project)
        return 0

    monkeypatch.setattr(display, "show", show)
    assert cli.main(["display", "--project", str(tmp_path / "project")]) == 0
    assert shown == [tmp_path / "project"]
    with pytest.raises(SystemExit):
        cli.main(["--project", str(tmp_path / "project"), "--strict", "display"])


def test_interrupt_while_forwarding_withdraws_it(
    workspace: Any, pod: list[Any], monkeypatch: pytest.MonkeyPatch
):
    def request(_folder: Path, command: str) -> str:
        pod.append(command)
        if command.startswith("forward"):
            raise KeyboardInterrupt
        return "Forwards: ..."

    monkeypatch.setattr(display.relay, "request", request)
    with pytest.raises(KeyboardInterrupt):
        display.show(workspace)
    assert pod[-2:] == ["forward 14500:40000", "unforward 14500:40000"]


def test_unexpected_password_is_refused(
    workspace: Any, pod: list[Any], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(display.subprocess, "Popen", popen(pod, b"x" * 10_000))
    with pytest.raises(ValueError, match="unexpected password"):
        display.show(workspace)
    assert not any(isinstance(c, str) for c in pod)  # nothing forwarded


def test_password_read_gives_up_on_a_stalled_pod(
    pod: list[Any], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(display.subprocess, "Popen", popen(pod, PASSWORD, False))
    assert display.read_password(CID, timeout=0.2) == PASSWORD


def test_client_output_cannot_control_the_terminal(capsys: pytest.CaptureFixture[str]):
    # OSC 52 would set the host's clipboard on terminals that allow it.
    script = "import sys; sys.stdout.write('\\x1b]52;c;aGk=\\x07bye\\n'); sys.exit(3)"
    assert display.run_client([sys.executable, "-c", script]) == 3
    assert capsys.readouterr().out == "?]52;c;aGk=?bye\n"


def test_client_is_ended_when_the_launcher_is_stopped(monkeypatch: pytest.MonkeyPatch):
    script = "import time; print('up', flush=True); time.sleep(60)"
    procs: list[Any] = []
    real = subprocess.Popen

    def track(*args: Any, **kwargs: Any) -> Any:
        procs.append(real(*args, **kwargs))
        return procs[-1]

    def stop(*_: object, **__: object) -> None:
        raise SystemExit(143)  # what the launcher's SIGTERM handler raises

    monkeypatch.setattr(display.subprocess, "Popen", track)
    monkeypatch.setattr("builtins.print", stop)
    with pytest.raises(SystemExit):
        display.run_client([sys.executable, "-c", script])
    assert procs[0].poll() is not None


def test_client_environment(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setenv("SSH_AUTH_SOCK", "/run/agent.sock")
    monkeypatch.setenv("PYTHONOPTIMIZE", "1")
    names = [
        "SSH_AUTH_SOCK",
        "PYTHONOPTIMIZE",
        "XPRA_EXPORT_ICON_DATA",
        "XPRA_SYNC_ICC",
    ]
    script = f"import os; print([os.environ.get(n) for n in {names}])"
    assert display.run_client([sys.executable, "-c", script]) == 0
    assert capsys.readouterr().out == "[None, None, '0', '0']\n"
