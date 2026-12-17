"""Opt-in real Podman, provider and browser test using a disposable checkout."""

import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from t3_pod import window
from t3_pod.endpoint import Endpoint
from t3_pod.runtime import Workspace, podman

from .browser_test import visit

CONFIG = """model_provider = "fixture"
[model_providers.fixture]
name = "Fixture"
base_url = "http://127.0.0.1:8199/v1"
wire_api = "responses"
"""


def claude_turn(cid: str) -> None:
    subprocess.run(
        ["podman", "exec", "-i", cid, "python3", "-"],
        input=Path(__file__).with_name("claude_turn.py").read_bytes(),
        check=True,
    )


def codex_turn(cid: str) -> None:
    subprocess.run(
        [
            "podman",
            "exec",
            "-i",
            cid,
            "sh",
            "-ec",
            "mkdir -p /root/.codex; cat >/root/.codex/config.toml",
        ],
        input=CONFIG,
        text=True,
        check=True,
    )
    podman("cp", str(Path(__file__).with_name("model.py")), cid + ":/tmp/model.py")
    podman("exec", "-d", cid, "python3", "/tmp/model.py")
    print(
        podman(
            "exec",
            cid,
            "timeout",
            "60",
            "t3",
            "thread",
            "start",
            ".",
            "Run the fixture test",
            "--provider",
            "codex",
            "--model",
            "gpt-5.4",
            "--worktree",
            "main",
            "--wait",
        ),
        flush=True,
    )
    print(
        podman(
            "exec",
            cid,
            "sh",
            "-ec",
            """
        cd /root/.t3/worktrees/*/*
        git branch --show-current | grep -Ex 't3/fixture-audit-[0-9a-f]{8}'
        grep -qx passed result46
        grep 'PASS Codex blocks IPv4 sockets' audit46.txt
        grep 'PASS Codex blocks IPv6 sockets' audit46.txt
        grep 'passed. Scope:' audit46.txt
        python3 check46.py
    """,
        ),
        flush=True,
    )


def run(workspace: Workspace, profile: Path) -> None:
    (profile / ".env").write_text("FIXTURE=visible\n")
    (profile / "bashrc").write_text(". ~/terminal-config/bashrc-default\n")
    (profile / "zshrc").write_text("ZSH_THEME=dst\n. ~/terminal-config/zshrc-default\n")
    # As many hosts have it. The preview browser's uid must still not read it.
    profile.chmod(0o755)
    with workspace.session(profile=profile, env_file=profile / ".env") as (
        cid,
        broker,
        _,
    ):
        podman(
            "exec",
            cid,
            "bash",
            "-ec",
            """
            for name in bashrc zshrc; do
                if echo change >> /user-terminal-config/$name; then exit 1; fi
                if rm -f /user-terminal-config/$name; then exit 1; fi
            done
            test ! -e /user-terminal-config/inputrc
            if [ "$(id -u)" = 0 ] && setpriv --reuid 1000 --regid 1000 \\
                --clear-groups cat /user-terminal-config/bashrc; then exit 1; fi
            cat /proc/[0-9]*/environ | tr '\\0' '\\n' | grep -qx SHELL=/usr/bin/zsh
            zsh -ic '[[ $ZSH_THEME == dst ]] && (( $+functions[git_prompt_info] ))'
            bash -ic 'printf "echo %s\\n" {1..3000} >> "$HISTFILE"; bash -ic true
                (( $(wc -l < "$HISTFILE") >= 3000 ))'
            bash -ic 'history -s echo bash-fixture; history -a'
            zsh -ic 'print -s echo zsh-fixture; fc -W'
            test /root/.config/terminal-config/.env -ef /user-terminal-config/.env
            test /root/.env -ef /user-terminal-config/.env
            grep -qx FIXTURE=visible /user-terminal-config/.env
            test ! -w /user-terminal-config/.env
            test -d /root/.codex && test -d /root/.claude
            echo transcript > /root/.codex/fixture-history
            echo transcript > /root/.claude/fixture-history
        """,
        )
        print(podman("exec", cid, "verify-sandbox"), flush=True)
        claude_turn(cid)
        for cmd in ("claude", "codex", "t3"):
            print(podman("exec", cid, cmd, "--version"), flush=True)
        codex_turn(cid)
        window.check()
        with tempfile.TemporaryDirectory() as browser_dir:
            visit(Endpoint(cid), Path(browser_dir), True)
            visit(Endpoint(cid), Path(browser_dir), False)
        broker.shutdown()
        podman(
            "exec",
            cid,
            "sh",
            "-ec",
            "! curl -qs --max-time 5 https://pypi.org/ -o /dev/null",
        )
    with disposable_workspace() as other:
        check_history(other, profile)
    with workspace.session({"github.com"}) as (cid, _, _):
        podman(
            "exec",
            cid,
            "sh",
            "-ec",
            "test ! -e /root/.codex/fixture-history && "
            "test ! -e /root/.claude/fixture-history && "
            "test ! -e /user-terminal-config/.env",
        )
        print(podman("exec", cid, "verify-sandbox"), flush=True)
        podman(
            "exec",
            cid,
            "sh",
            "-ec",
            """
            grep -qx passed /root/.t3/worktrees/*/*/result46
            t3 thread list | grep 'Run the fixture test'
        """,
        )
        print("PASS recreation and restricted egress")


def check_history(workspace: Workspace, profile: Path):
    with workspace.session({"github.com"}, profile) as (cid, _, _):
        podman(
            "exec",
            cid,
            "sh",
            "-ec",
            "test ! -s /user-terminal-config/.env && "
            "grep -q bash-fixture /user-terminal-config/.bash_eternal_history && "
            "grep -q zsh-fixture /user-terminal-config/.zsh_eternal_history && "
            "grep -qx transcript /root/.codex/fixture-history && "
            "grep -qx transcript /root/.claude/fixture-history",
        )
        print("PASS shared provider history and read-only environment file")


def cleanup(workspace: Workspace):
    if subprocess.call(["podman", "volume", "exists", workspace.volume]) == 0:
        podman("volume", "rm", workspace.volume)
    shutil.rmtree(workspace.state)


@contextmanager
def disposable_workspace():
    with tempfile.TemporaryDirectory() as folder:
        project = Path(folder)
        subprocess.run(["git", "init", "-q", "-b", "main", folder], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                folder,
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "-qm",
                "seed",
                "--allow-empty",
            ],
            check=True,
        )
        workspace = Workspace(project)
        if subprocess.call(["podman", "volume", "exists", workspace.volume]) != 1:
            raise RuntimeError("Expected a new volume")
        try:
            yield workspace
        finally:
            cleanup(workspace)


if __name__ == "__main__":
    with (
        disposable_workspace() as workspace,
        tempfile.TemporaryDirectory() as provider_dir,
    ):
        run(workspace, Path(provider_dir))
