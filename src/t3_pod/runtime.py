"""Create, inspect, then start a dedicated local Podman workspace."""

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

from .github import GitHub
from .proxy import Broker, destination

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "localhost/t3-pod:dev"
STATE = Path.home() / ".local/share/t3-pod"


def podman(*args: str) -> str:
    return subprocess.check_output(["podman", *args], text=True).strip()


def check_project(project: Path) -> None:
    if not project.is_dir() or project == Path.home() or len(project.parts) < 3:
        raise ValueError("Select a dedicated project directory")
    if any(
        p.resolve().is_relative_to(project)
        for p in (ROOT, STATE, Path.home(), Path("/usr/bin/python3"))
    ):
        raise ValueError(
            "The writable project must exclude the launcher, home and state"
        )
    if project.is_relative_to(STATE.resolve()) or any(
        c in str(project) for c in ',\n"'
    ):
        raise ValueError("Unsupported project path")


def validate(
    info: dict[str, Any], project: Path, bridge: Path, volume: str, image: str
):
    host = info["HostConfig"]
    if not (
        info["Image"] == image
        and info["Config"]["User"] == "1000:1000"
        and host["NetworkMode"] == "none"
        and host["ReadonlyRootfs"]
        and host["PidMode"] == "private"
        and host["IpcMode"] == "private"
        and not host["Privileged"]
        and not host["Devices"]
        and not host["CapAdd"]
        and not info["EffectiveCaps"]
        and not info["BoundingCaps"]
        and host["SecurityOpt"] == ["no-new-privileges"]
    ):
        raise ValueError("Unsafe container configuration")
    expected = {
        ("/workspace", "bind", str(project), True),
        ("/egress", "bind", str(bridge), False),
        ("/root/.t3", "volume", volume, True),
    }
    actual = {
        (
            m["Destination"],
            m["Type"],
            m["Name"] if m["Type"] == "volume" else m["Source"],
            m["RW"],
        )
        for m in info["Mounts"]
    }
    if len(info["Mounts"]) != 3 or actual != expected:
        raise ValueError("Unexpected container mounts")


@contextlib.contextmanager
def serving(server: Broker | GitHub):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield
    finally:
        server.shutdown()


@contextlib.contextmanager
def grant_directory(folder: Path):
    folder.mkdir(mode=0o700)
    try:
        yield folder
    finally:
        shutil.rmtree(folder)


class Workspace:
    def __init__(self, project: Path):
        self.project = project.resolve()
        check_project(self.project)
        key = hashlib.sha256(os.fsencode(self.project)).hexdigest()[:20]
        self.name = "t3-pod-" + key
        self.volume = self.name + "-threads"
        self.state = STATE / key
        self.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.record = self.state / "container"

    def current(self):
        if not self.record.exists():
            raise ValueError("No running session recorded for this project")
        cid = self.record.read_text()
        if (
            not re.fullmatch("[a-f0-9]{64}", cid)
            or podman("container", "inspect", "-f", "{{.Id}}", self.name) != cid
        ):
            raise ValueError("Container identity changed")
        return cid

    @contextlib.contextmanager
    def session(self, allowed: set[str] | None = None):
        with (
            (self.state / "lock").open("w") as lock,
            tempfile.TemporaryDirectory(prefix="t3-pod-", dir="/tmp") as tmp,
        ):
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError(
                    "Session running. Use window, verify or stop."
                ) from None
            bridge = Path(tmp)
            with (
                Broker(bridge / "proxy", allowed) as broker,
                serving(broker),
                self.container(bridge, allowed) as cid,
                grant_directory(self.state / cid) as folder,
                GitHub(bridge / "github", folder, allowed) as gh,
                serving(gh),
            ):
                yield cid, broker

    @contextlib.contextmanager
    def container(self, bridge: Path, allowed: set[str] | None):
        image = podman("image", "inspect", "-f", "{{.Id}}", IMAGE)
        sentinel = self.state / "host-only"
        sentinel.touch()
        control = "allow" if destination("pypi.org:443", allowed) else "deny"
        cid = podman(
            "create",
            "--pull=never",
            "--name",
            self.name,
            "--network=none",
            "--userns=keep-id:uid=1000,gid=1000",
            "--user=1000:1000",
            "-e",
            "HOME=/root",
            "--ipc=private",
            "--cap-drop=all",
            "--security-opt=no-new-privileges",
            "--read-only",
            "--http-proxy=false",
            "--tmpfs",
            "/root:rw,mode=700,U,notmpcopyup",
            "--log-driver=k8s-file",
            "--mount",
            f"type=bind,src={self.project},dst=/workspace,bind-nonrecursive",
            "--mount",
            f"type=bind,src={bridge},dst=/egress,ro,bind-nonrecursive",
            "-v",
            f"{self.volume}:/root/.t3",
            "-e",
            "HTTPS_PROXY=http://127.0.0.1:8181",
            "-e",
            "https_proxy=http://127.0.0.1:8181",
            "-e",
            f"T3_POD_SENTINEL={sentinel}",
            "-e",
            f"T3_POD_PYPI={control}",
            image,
        )
        try:
            validate(
                json.loads(podman("container", "inspect", cid))[0],
                self.project,
                bridge,
                self.volume,
                image,
            )
            podman("start", cid)
            self.record.write_text(cid)
            podman(
                "exec",
                cid,
                "curl",
                "-fs",
                "--retry",
                "15",
                "--retry-connrefused",
                "--retry-delay",
                "1",
                "--max-time",
                "4",
                "-o",
                "/dev/null",
                "http://127.0.0.1:3773/",
            )
            yield cid
        finally:
            podman("rm", "--ignore", "-f", "-t", "5", cid)
            self.record.unlink(missing_ok=True)
