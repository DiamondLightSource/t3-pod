"""Opt-in migration from a trusted pre-sharing image. See docs/how-to/migration.md."""

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from t3_pod import runtime
from t3_pod.runtime import podman

from .smoke import claude_turn, codex_turn, disposable_workspace


def threads(cid: str) -> set[str]:
    rows = json.loads(podman("exec", cid, "t3", "thread", "list", "--json"))
    return {
        row["threadId"]
        for row in rows
        if row["title"] == "Run the fixture test"
        and row["runtimeMode"] == "auto"
        and row["status"] == "completed"
        and row["providerInstanceId"] == "codex"
    }


def history(cid: str) -> set[str]:
    # Compare relative paths only. Never load provider transcripts.
    return set(
        podman(
            "exec",
            cid,
            "sh",
            "-ec",
            """
        cd /root
        for dir in .claude/projects .codex/sessions; do
            if test -d "$dir"; then find "$dir" -type f -name '*.jsonl'; fi
        done
    """,
        ).splitlines()
    )


def check_worktree(cid: str, thread: str) -> None:
    assert threads(cid) == {thread}
    podman(
        "exec",
        cid,
        "sh",
        "-ec",
        """
        test ! -e /workspaces/*/result46
        cd /root/.t3/worktrees/*/*
        git branch --show-current | grep -Ex 't3/fixture-audit-[0-9a-f]{8}'
        grep -qx passed result46
        python3 check46.py
    """,
    )


def migrate(previous: str, home: Path) -> None:
    with patch.object(Path, "home", return_value=home):
        shared = runtime.profile_path(None)
        named = runtime.profile_path("work")
    with disposable_workspace() as original, disposable_workspace() as other:
        # Only the trusted pre-sharing fixture predates version labels.
        # Resolve it locally and pin its ID for the first session alone.
        legacy_id = podman("image", "inspect", "-f", "{{.Id}}", previous)
        with (
            patch.object(runtime, "workspace_image", return_value=legacy_id),
            original.session(set()) as (cid, _, _),
        ):
            codex_turn(cid)
            (old_thread,) = threads(cid)
            assert history(cid)

        with original.session(set(), shared) as (cid, _, _):
            check_worktree(cid, old_thread)
            assert not history(cid)
            podman("exec", cid, "sh", "-ec", "test ! -e /root/.env")
        assert not (shared / ".env").exists()

        env = shared / ".env"
        env.write_text("FIXTURE=shared\n")
        with other.session(set(), shared, env) as (cid, _, _):
            assert not threads(cid)
            podman(
                "exec",
                cid,
                "sh",
                "-ec",
                """
                test ! -e /root/.t3/worktrees/*/*/result46
                grep -qx FIXTURE=shared /root/.env
                test ! -w /root/.env
            """,
            )
            claude_turn(cid)
            codex_turn(cid)
            (new_thread,) = threads(cid)
            assert new_thread != old_thread
            files = history(cid)
            for provider in (".codex", ".claude"):
                assert any(path.startswith(provider + "/") for path in files)

        with original.session(set(), shared) as (cid, _, _):
            check_worktree(cid, old_thread)
            assert history(cid) == files
            # Simulate --no-env-file. Unit tests cover CLI discovery.
            podman("exec", cid, "sh", "-ec", "test ! -e /root/.env")

        with other.session(set(), named) as (cid, _, _):
            check_worktree(cid, new_thread)
            assert not history(cid)
            claude_turn(cid)
            separate = history(cid)
            assert separate and separate.isdisjoint(files)

        with other.session(set(), None, env) as (cid, _, _):
            check_worktree(cid, new_thread)
            assert not history(cid)
            podman(
                "exec",
                cid,
                "sh",
                "-ec",
                """
                grep -qx FIXTURE=shared /root/.env
                test ! -w /root/.env
            """,
            )

        with other.session(set(), named) as (cid, _, _):
            assert history(cid) == separate
        print("PASS profile migration, provider history and T3 worktree recreation")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        migrate(sys.argv[1], Path(folder))
