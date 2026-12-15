"""Run with uv run python -m tests.live_tools IMAGE using a disposable image."""

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from t3_pod import cli, runtime
from t3_pod.runtime import ARCHIVES, Workspace, podman


def smoke(root: Path):
    runtime.STATE = root / "state"
    image = runtime.workspace_image(sys.argv[1])
    project = root / "project"
    project.mkdir()
    workspace = Workspace(project)
    try:
        with patch.object(runtime, "workspace_image", return_value=image):
            exercise(workspace, root, project)
    finally:
        podman("volume", "rm", workspace.volume)


def exercise(workspace: Workspace, root: Path, project: Path):
    env = root / "fixture.env"
    env.write_text("FIXTURE=visible\n")
    args = ["--project", str(project), "install"]
    source = root / "inputs"
    output = root / "outputs"
    source.mkdir()
    output.mkdir()
    with workspace.session(
        set(ARCHIVES),
        env_file=env,
        mounts=((source, False), (output, True)),
        live_tools=True,
    ) as (cid, _):

        def server():
            children = podman("exec", cid, "cat", "/proc/1/task/1/children")
            pid = children.split()[0]
            assert "t3" in podman("exec", cid, "readlink", f"/proc/{pid}/exe")
            return pid, podman("exec", cid, "cat", f"/proc/{pid}/stat").split()[21]

        before = server()
        assert cli.main(["tcp", "--project", str(project)]) == 0
        assert cli.main(["https", "--project", str(project), "--deny-all"]) == 0
        assert cli.main([*args, "tree"]) == 1
        assert cli.main(["https", "--project", str(project), "--reset"]) == 0
        for tool in ("tree", "hello"):
            assert cli.main([*args, tool]) == 0
            print(podman("exec", cid, tool, "--version"))
        assert before == server()
        podman(
            "exec",
            cid,
            "sh",
            "-ec",
            """
            test "$(id -u)" = 1000
            test -d /mnt/inputs && test ! -w /mnt/inputs
            test -w /mnt/outputs
            test "$(command -v tree)" = /opt/live-bin/tree
            test ! -e /egress/archive
            test ! -w /opt/live-bin && test ! -w /opt/live-bin/tree
            test ! -w /etc/t3code/policy.json
            test ! -w /usr/local/bin/verify-sandbox
            test ! -w /root/.env
            grep -qx FIXTURE=visible /root/.env
            ! command -v sudo
        """,
        )
        print(podman("exec", cid, "/usr/local/bin/verify-sandbox"))
    with workspace.session(set(ARCHIVES), live_tools=True) as (cid, _):
        podman("exec", cid, "sh", "-ec", "test ! -e /opt/live-bin/tree")
    with workspace.session(set(ARCHIVES)) as (cid, _):
        assert cli.main([*args, "tree"]) == 1
        podman("exec", cid, "sh", "-ec", "test ! -d /opt/live-bin")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        smoke(Path(tmp))
