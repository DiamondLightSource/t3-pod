"""Opt-in real Podman, provider and browser test using a disposable checkout."""

import shutil
import subprocess
import tempfile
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


def run(workspace: Workspace) -> None:
    with workspace.session() as (cid, broker):
        print(podman("exec", cid, "verify-sandbox"), flush=True)
        subprocess.run(
            ["podman", "exec", "-i", cid, "python3", "-"],
            input=Path(__file__).with_name("claude_turn.py").read_bytes(),
            check=True,
        )
        for cmd in ("claude", "codex", "t3"):
            print(podman("exec", cid, cmd, "--version"), flush=True)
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
        window.check()
        with tempfile.TemporaryDirectory() as profile:
            visit(Endpoint(cid), Path(profile), True)
            visit(Endpoint(cid), Path(profile), False)
        broker.shutdown()
        podman(
            "exec",
            cid,
            "sh",
            "-ec",
            "! curl -qs --max-time 5 https://pypi.org/ -o /dev/null",
        )
    with workspace.session({"github.com"}) as (cid, _):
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


def main() -> None:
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
        try:
            run(workspace)
        finally:
            podman("volume", "rm", workspace.volume)
            shutil.rmtree(workspace.state)


if __name__ == "__main__":
    main()
