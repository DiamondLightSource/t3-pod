"""Opt-in Linux host acceptance tests. Run pytest explicitly on this file."""

import contextlib
import json
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator
from pathlib import Path
from unittest.mock import patch

import pytest

from t3_pod import __version__, cli, devcontainer, relay, runtime, settings
from t3_pod.runtime import Workspace, podman

from . import providers

LOCAL = "127.0.0.1"
BASE = "ghcr.io/diamondlightsource/ubuntu-devcontainer:resolute"
FLAGS = ("--isolated", "--no-gh-auth")


def require_host() -> None:
    if os.getenv("T3_POD_TEST_HOST") != "1":
        pytest.fail("Set T3_POD_TEST_HOST=1 on a disposable Linux host")
    if (
        sys.platform != "linux"
        or platform.machine() != "x86_64"
        or os.getuid() == 0
        or os.getenv("container")
        or Path("/run/.containerenv").exists()
        or Path("/.dockerenv").exists()
    ):
        pytest.fail("Run outside containers as a non-root user on x86-64 Linux")
    if os.getenv("CONTAINER_HOST") or os.getenv("CONTAINER_CONNECTION"):
        pytest.fail("Use local Podman")


@pytest.fixture(scope="module", autouse=True)
def preflight(record_testsuite_property: Callable[[str, str], None]) -> None:
    require_host()
    for tool in ("git", "podman", "nsenter", "ip", "nft"):
        if not shutil.which(tool, path=relay.SBIN):
            pytest.fail(f"Missing host tool: {tool}")
    if podman("info", "--format", "{{.Host.Security.Rootless}}") != "true":
        pytest.fail("Use rootless Podman")
    record_testsuite_property("t3-pod", __version__)
    record_testsuite_property(
        "commit",
        subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
    )
    record_testsuite_property("podman", podman("--version"))
    record_testsuite_property("image", runtime.workspace_image(runtime.IMAGE))


@contextlib.contextmanager
def process(
    command: list[str], output: int | None = None
) -> Generator[subprocess.Popen[str]]:
    # Let the owner unwind its session on timeouts and failed assertions.
    with subprocess.Popen(
        command,
        text=True,
        start_new_session=True,
        stdin=subprocess.PIPE if output is not None else subprocess.DEVNULL,
        stdout=output,
        stderr=subprocess.STDOUT,
    ) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGINT)
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)


class Project:
    def __init__(self, root: Path):
        self.root = root
        self.path = root / "work/project"
        self.path.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", self.path], check=True)
        self.workspace = Workspace(self.path)
        self.profile = root / "profiles/default"

    def dev(self) -> None:
        config = self.path / devcontainer.CONFIG
        config.parent.mkdir()
        (self.path / "Dockerfile").write_text(f"FROM {BASE}\n")
        config.write_text(
            json.dumps(
                {
                    "build": {"dockerfile": "../Dockerfile", "context": "."},
                    "workspaceMount": (
                        f"type=bind,source={self.path.parent},target=/workspaces"
                    ),
                    "workspaceFolder": "/workspaces/project",
                    # As python-copier-template projects do.
                    "mounts": [
                        f"type=bind,source={self.profile},target=/user-terminal-config"
                    ],
                    "postCreateCommand": "echo created >> .creates",
                }
            )
        )

    def command(self, *args: str) -> list[str]:
        return [sys.executable, "-m", "tests.host_acceptance", str(self.root), *args]

    def run(self, *args: str, answers: str = "", refused: str = "") -> str:
        with process(self.command(*args), subprocess.PIPE) as proc:
            output, _ = proc.communicate(answers, timeout=300)
            if refused:
                assert proc.returncode == 1 and refused in output, output
            else:
                assert proc.returncode == 0, output
            return output.strip()

    def execute(
        self, script: str, *flags: str, answers: str = "", refused: str = ""
    ) -> str:
        return self.run(
            *flags, "exec", "--", "sh", "-ec", script, answers=answers, refused=refused
        )

    @contextlib.contextmanager
    def session(
        self, *flags: str, stop: bool = False, isolated: bool = True
    ) -> Generator[None]:
        # A real foreground owner. A file written by exec proves the brokers and
        # T3 are ready. Avoid a pipe that could fill with build output.
        done = self.path / ".done"
        ready = self.path / ".ready"
        with (
            tempfile.TemporaryFile("w+") as log,
            process(
                self.command(
                    *(FLAGS if isolated else FLAGS[1:]),
                    *flags,
                    "exec",
                    "--",
                    "sh",
                    "-ec",
                    "touch .ready; while [ ! -f .done ]; do sleep 0.2; done",
                ),
                log.fileno(),
            ) as proc,
        ):
            assert proc.stdin
            # If startup already failed, report the launcher log below.
            with contextlib.suppress(BrokenPipeError), proc.stdin:
                proc.stdin.write("y\ny\n")
            deadline = time.monotonic() + 300
            while not ready.exists():
                if proc.poll() is not None or time.monotonic() > deadline:
                    log.seek(0)
                    pytest.fail("Launch failed or timed out\n" + log.read())
                time.sleep(0.1)
            yield
            if stop:
                assert proc.poll() is None
                self.run("stop")
            else:
                done.touch()
            if proc.wait(timeout=45) and not stop:
                log.seek(0)
                pytest.fail(log.read())


def remove_volumes(ws: Workspace) -> None:
    volumes = podman("volume", "ls", "-q", "--filter", f"name=^{ws.name}-").split()
    owned = {ws.volume, ws.name + "-devcontainer-threads"}.intersection(volumes)
    if owned:
        podman("volume", "rm", *sorted(owned))


@contextlib.contextmanager
def disposable() -> Generator[Project]:
    # Keep the parent workspace separate from launcher state, even when writable.
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        root = Path(tmp)
        with (
            patch.object(runtime, "STATE", root / "state"),
            patch.object(devcontainer, "STATE", root / "state"),
            contextlib.ExitStack() as cleanup,
        ):
            project = Project(root)
            ws = project.workspace
            cleanup.callback(remove_volumes, ws)
            cleanup.callback(podman, "rm", "--ignore", "-f", ws.name)
            yield project


@pytest.fixture
def project() -> Generator[Project]:
    with disposable() as p:
        yield p


@pytest.mark.parametrize("kind", ["dedicated", "devcontainer"])
@pytest.mark.parametrize("strict", [False, True], ids=["default", "strict"])
def test_verify(project: Project, kind: str, strict: bool):
    if kind == "devcontainer":
        project.dev()
    flags = ["--" + kind]
    if strict:
        flags.append("--strict")
    with project.session(*flags):
        report = project.run("verify")
        assert (
            "passed. Scope: current container" in report and "INCOMPLETE" not in report
        )
        project.execute(
            "test -f ~/.agents/skills/verify-sandbox/SKILL.md; "
            "test -f ~/.claude/skills/verify-sandbox/SKILL.md; touch writable"
        )
        assert (project.path / "writable").is_file()
        project.run("start", refused="Session running")
        project.run("reset", refused="Session running")
    if strict:
        assert project.workspace.saved() is None
    else:
        assert project.workspace.kept()


@pytest.mark.parametrize("strict", [False, True], ids=["default", "strict"])
def test_terminal_config(project: Project, strict: bool):
    project.dev()
    profile = project.profile
    profile.mkdir(parents=True)
    (profile / "bashrc").write_text("source ~/terminal-config/bashrc-default\n")
    (profile / ".env").write_text("FIXTURE=visible\n")
    flags = ("--devcontainer", "--strict") if strict else ("--devcontainer",)
    with project.session(*flags, isolated=False):
        project.execute("""
            cd /user-terminal-config
            for name in bashrc .env; do
                if echo change >> $name; then exit 1; fi
                if rm -f $name; then exit 1; fi
            done
            grep -qx FIXTURE=visible ~/.env
            test ~/.config/terminal-config/bashrc -ef bashrc
            cat /etc/claude-code/.claude/skills/gh-auth/SKILL.md > /dev/null
            cat /etc/claude-code/.claude/skills/verify-sandbox/SKILL.md > /dev/null
            bash -ic 'history -s echo bash-fixture; history -a'
            zsh -ic 'print -s echo zsh-fixture; fc -W'
        """)
        report = project.run("verify")
        assert "INCOMPLETE" not in report, report
        assert "PASS read-only /user-terminal-config/bashrc" in report
    assert "bash-fixture" in (profile / ".bash_eternal_history").read_text()
    assert "zsh-fixture" in (profile / ".zsh_eternal_history").read_text()
    assert (profile / "zshrc").is_file()  # The image's script added its template.
    project.execute(
        """
        cd /user-terminal-config
        test ! -e .env
        if grep -qs fixture .*_eternal_history; then exit 1; fi
        bash -ic 'history -s echo isolated; history -a'
        grep -q isolated .bash_eternal_history
        """,
        *FLAGS,
        *flags,
        answers="y\ny\n",
    )
    assert "isolated" not in (profile / ".bash_eternal_history").read_text()


@pytest.mark.skipif(
    os.getenv("T3_POD_TEST_LAN") != "1", reason="opt in to LAN listeners"
)
@pytest.mark.parametrize("profile", ["default", "strict"])
def test_lan(profile: str):
    # This smoke test substitutes the host address for a private device.
    # Run in its own process so its relay patches and listeners die with it.
    with process(
        [sys.executable, "-m", "tests.relay_smoke", "devcontainer", profile]
    ) as proc:
        assert proc.wait(timeout=600) == 0


def test_provider_profiles(project: Project):
    with disposable() as other:
        profile = project.root / "profile"
        profile.mkdir()
        providers.check(project.workspace, other.workspace, profile)


def test_stop(project: Project):
    with project.session(stop=True):
        project.execute("touch /opt/before-stop")
    assert not project.workspace.running()
    project.execute("test -f /opt/before-stop", "--yes")


def test_build_approval(project: Project):
    project.dev()
    flags = (*FLAGS, "--devcontainer")
    project.execute("true", *flags, "--yes", refused="first launch")
    project.execute(
        "touch /opt/kept; touch ~/.t3/history-marker", *flags, answers="y\ny\n"
    )
    (project.path / "source.txt").touch()
    project.execute("test -f /opt/kept", "--yes")
    assert (project.path / ".creates").read_text().splitlines() == ["created"]
    dockerfile = project.path / "Dockerfile"
    with dockerfile.open("a") as stream:
        stream.write("# modified\n")
    project.execute("true", "--yes", refused="build inputs changed")
    project.execute(
        "test ! -e /opt/kept; test -f ~/.t3/history-marker", answers="y\ny\n"
    )
    assert (project.path / ".creates").read_text().splitlines() == ["created"] * 2
    (project.path / ".devcontainer/untracked").touch()
    project.execute("true", "--yes", refused="build inputs changed")


def test_siblings(project: Project):
    project.dev()
    sibling = project.path.parent / "sibling"
    sibling.write_text("protected\n")
    flags = (*FLAGS, "--devcontainer", "--strict")
    for writable in (False, True, False):
        extra = ("--writable-parent",) if writable else ()
        project.execute(
            "grep -qx protected ../sibling; "
            + (
                "echo changed >> ../sibling"
                if writable
                else "if echo unexpected >> ../sibling; then exit 1; fi"
            ),
            *flags,
            *extra,
            answers="y\ny\n",
        )
        assert sibling.read_text() == (
            "protected\nchanged\n" if writable else "protected\n"
        )
        sibling.write_text("protected\n")


def test_reset(project: Project):
    project.dev()
    flags = (*FLAGS, "--devcontainer")
    project.execute(
        "touch /opt/local-change ~/.t3/history-marker source.txt",
        *flags,
        answers="y\ny\n",
    )
    project.execute("test -f /opt/local-change", "--yes")
    project.run("reset")
    assert not (project.workspace.state / "options.json").exists()
    output = project.execute(
        "test ! -e /opt/local-change; test -f ~/.t3/history-marker; test -f source.txt",
        *flags,
        answers="y\ny\n",
    )
    assert "Start and remember these settings?" in output


def test_policy_isolation(project: Project):
    with disposable() as other, project.session(), other.session():
        original = other.run("https", "--list")
        assert original == "Fully open: any public host on port 443"
        assert set(project.run("https", "--agents-only").splitlines()) == {
            "api.anthropic.com",
            "platform.claude.com",
            "chatgpt.com",
            "auth.openai.com",
        }
        project.run("verify")
        assert project.run("https", "--deny-all") == "All destinations denied"
        assert other.run("https", "--list") == original
        project.run("verify")
        other.run("verify")
        assert project.run("https", "--reset") == original
        project.run("verify")


@pytest.mark.skipif(
    os.getenv("T3_POD_TEST_APT") != "1", reason="opt in to apt downloads"
)
def test_apt(project: Project):
    project.dev()
    project.execute(
        "apt-get update && apt-get install -y cowsay && /usr/games/cowsay ready",
        *FLAGS,
        "--devcontainer",
        answers="y\ny\n",
    )
    assert "survived" in project.execute("/usr/games/cowsay survived", "--yes")


def test_forward(project: Project):
    with project.session():
        # The service stays alive after withdrawal. Bind the port in the
        # pod itself so a parallel run cannot collide with it.
        cid = project.workspace.current()
        podman(
            "exec",
            "-d",
            cid,
            "python3",
            "-c",
            """
import socket
from pathlib import Path
with socket.create_server(('127.0.0.1', 0)) as server:
    Path('.port.tmp').write_text(str(server.getsockname()[1]))
    Path('.port.tmp').rename('.port')
    while True:
        with server.accept()[0] as peer:
            peer.sendall(b'pod')
""",
        )
        port_file = project.path / ".port"
        for _ in range(100):
            if port_file.exists():
                break
            time.sleep(0.1)
        port = int(port_file.read_text())
        with socket.create_server((LOCAL, 0)) as listener:
            address = listener.getsockname()
        mapping = f"{port}:{address[1]}"
        project.run("forward", mapping)
        with socket.create_connection(address, timeout=10) as client:
            with client.makefile("rb") as stream:
                assert stream.read(3) == b"pod"
        project.run("forward", "--revoke", mapping)
        with pytest.raises(ConnectionRefusedError):
            socket.create_connection(address, timeout=5).close()
        podman(
            "exec",
            cid,
            "python3",
            "-c",
            f"import socket; s=socket.create_connection(('127.0.0.1',{port}),5); "
            "assert s.makefile('rb').read(3)==b'pod'",
        )


@pytest.fixture
def flaky(project: Project) -> Path:
    """A folder whose podman fails the calls that its flag files name. Only
    commands with this folder first on PATH see it."""
    folder = project.root / "flaky"
    folder.mkdir()
    script = folder / "podman"
    script.write_text(
        "#!/bin/sh\n"
        f'[ -e {folder}/no-start ] && [ "$1" = start ] && exit 125\n'
        f'[ -e {folder}/no-answer ] && [ "$1 $2" = "container inspect" ] '
        "&& exit 125\n"
        f'exec {shutil.which("podman")} "$@"\n'
    )
    script.chmod(0o755)
    return folder


def test_failed_start(project: Project, flaky: Path):
    project.execute("touch /opt/kept", *FLAGS, "--dedicated", answers="y\n")
    (flaky / "no-start").touch()
    with patch.dict(os.environ, PATH=f"{flaky}:{os.environ['PATH']}"):
        project.execute("true", "--yes", refused="t3-pod reset")
    project.execute("test -f /opt/kept", "--yes")


def test_no_answer(project: Project, flaky: Path):
    ports: list[int] = []
    for _ in range(3):
        with socket.create_server((LOCAL, 0)) as listener:
            ports.append(listener.getsockname()[1])
    first, second, third = (f"{port}:{port}" for port in ports)
    fake = patch.dict(os.environ, PATH=f"{flaky}:{os.environ['PATH']}")
    with contextlib.ExitStack() as stack:
        with fake:
            stack.enter_context(project.session("--dedicated"))
        project.run("forward", first)
        assert project.run("forward", second) == f"Forwards: {first}; {second}"
        (flaky / "no-answer").touch()
        # This command gets an answer, so it is the session that refuses.
        project.run("forward", third, refused="Podman did not answer")
        with fake:
            output = project.run("forward", "--revoke", first)
        assert output == f"Forwards: {second}"
        (flaky / "no-answer").unlink()
        assert project.run("forward") == f"Forwards: {second}"


def test_reverse(project: Project):
    with project.session(), socket.create_server((LOCAL, 0)) as server:
        server.settimeout(15)
        address = server.getsockname()
        port = address[1]
        grant = f"{LOCAL}:{port}"
        refused = f"""
import socket
try:
    socket.create_connection(('127.0.0.1', {port}), 5)
except ConnectionRefusedError:
    print('refused')
else:
    raise AssertionError('unexpected connection')
"""
        probe = f"""
import socket
with socket.create_connection(('127.0.0.1', {port}), 30) as peer:
    peer.sendall(b'ping')
    assert peer.recv(1) == b'!'
    peer.sendall(b'OK')
    try:
        assert peer.recv(1) == b''
    except ConnectionResetError:
        pass
"""
        cid = project.workspace.current()
        assert podman("exec", cid, "python3", "-c", refused) == "refused"
        project.run("tcp", "--grant", grant)
        with (
            process(["podman", "exec", cid, "python3", "-c", probe]) as client,
            server.accept()[0] as peer,
            peer.makefile("rb") as stream,
        ):
            peer.settimeout(15)
            assert stream.read(4) == b"ping"
            peer.sendall(b"!")
            assert stream.read(2) == b"OK"
            project.run("tcp", "--revoke", grant)
            assert client.wait(timeout=15) == 0
            with contextlib.suppress(ConnectionResetError):
                assert stream.read(1) == b""
        assert podman("exec", cid, "python3", "-c", refused) == "refused"
        with (
            socket.create_connection(address, timeout=5) as local,
            server.accept()[0] as host_peer,
        ):
            host_peer.sendall(b"!")
            assert local.recv(1) == b"!"


if __name__ == "__main__":
    # Redirect host state and defaults. Exercise the real parser, approval
    # records, launcher, Podman and control sockets in separate processes.
    require_host()
    root = Path(sys.argv[1])
    runtime.STATE = devcontainer.STATE = root / "state"
    settings.config_path = lambda: root / "empty.toml"

    def profile(name: str | None) -> Path:
        return root / "profiles" / (name or "default")

    runtime.profile_path = devcontainer.profile_path = profile
    os.chdir(root / "work/project")
    sys.exit(cli.main(sys.argv[2:]))
