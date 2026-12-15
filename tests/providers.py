"""Offline rootless Podman checks with disposable profiles and no grants."""

import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from t3_pod.runtime import Workspace, podman

from .smoke import cleanup


def turn(cid: str):
    subprocess.run(
        ["podman", "exec", "-i", cid, "python3", "-"],
        input=Path(__file__).with_name("claude_turn.py").read_bytes(),
        check=True,
    )


def check(first: Workspace, second: Workspace, profile: Path):
    settings = profile / ".claude.json"
    fixture: dict[str, object] = {
        "mcpServers": {},
        "hasCompletedOnboarding": True,
        "fixture": "shared",
    }
    settings.write_text(json.dumps(fixture))
    env = profile / ".env"
    env.write_text("FIXTURE=visible\n")
    with (
        first.session(set(), profile, env) as (a, _, _),
        second.session(set(), profile) as (b, _, _),
    ):
        podman(
            "exec",
            a,
            "sh",
            "-ec",
            "test ! -w /root/.env; echo shared > /root/.codex/history-test",
        )
        podman(
            "exec",
            b,
            "sh",
            "-ec",
            "test ! -e /root/.env; grep -qx shared /root/.codex/history-test",
        )
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(turn, (a, b)))
        saved = json.loads(settings.read_text())
        assert saved.items() >= fixture.items()
        assert "firstStartTime" in saved
        # A bind mount pins the inode. Claude currently falls back to in-place
        # writes when rename fails. Host replacements need a fresh session.
        podman(
            "exec",
            a,
            "python3",
            "-c",
            """
import errno, os
open('/root/replacement', 'w').close()
try:
    os.replace('/root/replacement', '/root/.claude.json')
except OSError as error:
    assert error.errno == errno.EBUSY
else:
    raise AssertionError('unexpected file mount replacement')
""",
        )
        replacement = profile / "replacement"
        replacement.write_text(json.dumps({"fixture": "new"}))
        replacement.replace(settings)
        for cid in (a, b):
            assert (
                json.loads(podman("exec", cid, "cat", "/root/.claude.json"))["fixture"]
                == "shared"
            )
    with first.session(set(), profile) as (cid, _, _):
        assert (
            json.loads(podman("exec", cid, "cat", "/root/.claude.json"))["fixture"]
            == "new"
        )
    with first.session(set()) as (a, _, _), second.session(set()) as (b, _, _):
        for cid in (a, b):
            podman("exec", cid, "test", "!", "-e", "/root/.codex/history-test")
    left, right = profile.with_name("left"), profile.with_name("right")
    with (
        first.session(set(), left) as (a, _, _),
        second.session(set(), right) as (b, _, _),
    ):
        for home in (".codex", ".claude"):
            marker = f"/root/{home}/login-fixture"
            podman("exec", a, "touch", marker)
            assert (left / home / "login-fixture").is_file()
            podman("exec", b, "test", "!", "-e", marker)
            podman("exec", b, "touch", marker)
            assert (right / home / "login-fixture").is_file()
    print("PASS concurrent Claude writes, atomic replacement, recreation and isolation")


def main():
    if podman("info", "--format", "{{.Host.Security.Rootless}}") != "true":
        raise SystemExit("Use rootless Podman")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("first", "second", "profile"):
            (root / name).mkdir()
        first, second = Workspace(root / "first"), Workspace(root / "second")
        try:
            check(first, second, root / "profile")
        finally:
            cleanup(first)
            cleanup(second)


if __name__ == "__main__":
    main()
