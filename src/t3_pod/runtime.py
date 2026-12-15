"""Create, inspect, then start a dedicated local Podman workspace."""

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import __version__, relay
from .control import Control, address
from .github import GitHub
from .proxy import Broker, Policy, destination

if TYPE_CHECKING:
    from .devcontainer import Plan

ROOT = Path(__file__).resolve().parent.parent
IMAGE_TAG = __version__.replace("+", "_")
IMAGE = "localhost/t3-pod:" + IMAGE_TAG
REGISTRY = "ghcr.io/diamondlightsource/t3-pod"
VERSION_LABEL = "org.opencontainers.image.version"
ARCHIVES = frozenset({"archive.ubuntu.com", "security.ubuntu.com"})
STATE = Path.home() / ".local/share/t3-pod"
# Shared by the dedicated image and devcontainers. validate() and
# engine.check() expect exactly this. Devcontainers run as root in the
# default rootless mapping, where root is the host user.
HARDENING = (
    "--pull=never",
    "--network=none",
    "--ipc=private",
    "--cap-drop=all",
    "--security-opt=no-new-privileges",
    # SELinux denies container_t connecting to the host broker sockets.
    "--security-opt=label=disable",
    "--read-only",
    "--http-proxy=false",
    "-e",
    "HTTPS_PROXY=http://127.0.0.1:8181",
    "-e",
    "https_proxy=http://127.0.0.1:8181",
)


def podman(*args: str) -> str:
    return subprocess.check_output(["podman", *args], text=True).strip()


def workspace_image(reference: str = IMAGE) -> str:
    """Check the label and return the immutable ID from the same inspection."""
    try:
        info = json.loads(podman("image", "inspect", reference))[0]
    except subprocess.CalledProcessError as error:
        raise ValueError(
            f"Cannot inspect {reference}. Run t3-pod build or t3-pod pull."
        ) from error
    labels: dict[str, str] = info.get("Labels") or {}
    if labels.get(VERSION_LABEL) != __version__:
        raise ValueError(
            f"Expected workspace version {__version__}. "
            "Run t3-pod build or t3-pod pull."
        )
    return info["Id"]


def pull_image() -> None:
    if "+" in __version__ or ".dev" in __version__:
        raise ValueError("Use t3-pod build for development versions")
    reference = f"{REGISTRY}:{__version__}"
    image = podman("pull", "--quiet", reference)
    podman("tag", workspace_image(image), IMAGE)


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


def profile_path(name: str | None) -> Path:
    # Sites often link ~/.config or the profile itself to other storage. The
    # links live in the user's own config, which the agent cannot write.
    # Later checks still reject symlinks inside the profile.
    config = (Path.home() / ".config").resolve()
    if name is None:
        return (config / "terminal-config").resolve()
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", name):
        raise ValueError("Use a short profile name without path separators")
    return (config / "t3-pod/profiles" / name).resolve()


Mount = tuple[Path, str, bool]


def check_tree(path: Path) -> None:
    pending = [path]
    while pending:
        entry = pending.pop()
        info = entry.lstat()
        if stat.S_ISDIR(info.st_mode):
            if entry != path and entry.is_mount():
                raise ValueError(f"Nested filesystem in mount: {str(entry)!r}")
            pending.extend(entry.iterdir())
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError(f"Unsafe mount entry: {str(entry)!r}")


def extra_mounts(
    requests: tuple[tuple[Path, bool], ...],
    project: Path,
    profile: Path | None,
    env_file: Path | None,
) -> list[Mount]:
    if not requests:
        return []
    home = Path.home()
    launcher = ROOT.parent if (ROOT.parent / "t3-pod").is_file() else ROOT
    protected = [
        project,
        launcher,
        Path(sys.executable),
        Path(sys.argv[0]),
        STATE,
        profile_path(None),
        home / ".config/t3-pod",
        Path("/proc"),
        Path("/sys"),
        Path("/dev"),
        Path("/run"),
        Path("/usr/bin/python3"),
    ]
    protected.extend(p for p in (profile, env_file) if p is not None)
    storage = json.loads(podman("info", "--format", "{{json .Store}}"))
    protected.extend(
        Path(storage[key]) for key in ("graphRoot", "runRoot", "volumePath")
    )
    excluded = [p.resolve() for p in protected]
    mounts: list[Mount] = []
    names: set[str] = set()
    for path, writable in requests:
        source = path.expanduser().absolute()
        if (
            len(source.parts) < 3
            or not str(source).isprintable()
            or any(c in str(source) for c in ',"')
            or ".." in source.parts
            or any(p.is_symlink() for p in (source, *source.parents))
            or home.is_relative_to(source)
            or source.name in names
            or any(
                p.is_relative_to(source) or source.is_relative_to(p) for p in excluded
            )
        ):
            raise ValueError(f"Unsafe or overlapping mount: {str(source)!r}")
        check_tree(source)
        names.add(source.name)
        excluded.append(source)
        mounts.append((source, f"/mnt/{source.name}", writable))
    return mounts


def provider_mounts(
    profile: Path | None, project: Path, env_file: Path | None = None
) -> list[Mount]:
    mounts: list[Mount] = []
    if env_file is not None:
        if (
            env_file.resolve() != env_file
            or not env_file.is_file()
            or env_file.stat().st_nlink != 1
            or any(c in str(env_file) for c in ',\n"')
        ):
            raise ValueError("Use a regular environment file without symlinks")
        mounts.append((env_file, "/user-terminal-config/.env", False))
    if profile is None:
        return mounts
    if (
        profile.resolve() != profile
        or any(c in str(profile) for c in ',\n"')
        or project.is_relative_to(profile)
        or profile.is_relative_to(project)
    ):
        raise ValueError("Use a real profile directory separate from the project")
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in (".codex", ".claude", ".claude.json"):
        source = profile / name
        if source.is_symlink():
            raise ValueError(f"Refusing symlink in provider profile: {name}")
        if name in (".codex", ".claude"):
            source.mkdir(mode=0o700, exist_ok=True)
        else:
            # Two projects can initialize the same profile concurrently.
            fd = os.open(profile, os.O_DIRECTORY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                if not source.exists():
                    with source.open("x") as out:
                        out.write("{}\n")
                if (
                    source.is_symlink()
                    or not source.is_file()
                    or source.stat().st_nlink != 1
                ):
                    raise ValueError(f"Expected a regular provider file: {name}")
            finally:
                os.close(fd)
        mounts.append((source, "/root/" + name, True))
    return mounts


def validate(
    info: dict[str, Any],
    project: Path,
    bridge: Path,
    volume: str,
    image: str,
    binds: list[Mount] | None = None,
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
        and host["SecurityOpt"] == ["no-new-privileges", "label=disable"]
    ):
        raise ValueError("Unsafe container configuration")
    expected = {
        ("/workspace", "bind", str(project), True),
        ("/egress", "bind", str(bridge), False),
        ("/root/.t3", "volume", volume, True),
    }
    expected.update((dest, "bind", str(src), rw) for src, dest, rw in binds or [])
    actual = {
        (
            m["Destination"],
            m["Type"],
            m["Name"] if m["Type"] == "volume" else m["Source"],
            m["RW"],
        )
        for m in info["Mounts"]
    }
    if len(info["Mounts"]) != len(expected) or actual != expected:
        raise ValueError("Unexpected container mounts")


@contextlib.contextmanager
def serving(server: Broker | GitHub | Control | relay.Control):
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


def require_archives(allowed: set[str] | None):
    if not all(destination(h + ":443", allowed) for h in ARCHIVES):
        raise ValueError("Live tools require Ubuntu archive and security HTTPS access")


@contextlib.contextmanager
def archive_proxy(folder: Path, policy: Policy):
    with (
        address(folder, "archive") as path,
        Broker(Path(path), policy, exact_hosts=ARCHIVES) as broker,
        serving(broker),
    ):
        yield


class Workspace:
    def __init__(self, project: Path):
        self.project = project.resolve()
        check_project(self.project)
        key = hashlib.sha256(os.fsencode(self.project)).hexdigest()[:20]
        self.name = "t3-pod-" + key
        self.image = IMAGE
        self.devcontainer: Plan | None = None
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
    def session(
        self,
        allowed: set[str] | None = None,
        profile: Path | None = None,
        env_file: Path | None = None,
        mounts: tuple[tuple[Path, bool], ...] = (),
        live_tools: bool = False,
    ):
        if live_tools and (self.image != IMAGE or self.devcontainer):
            raise ValueError("--live-tools requires the dedicated image")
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
            policy = Policy(allowed)
            if live_tools:
                require_archives(allowed)
                if any(c in str(self.state) for c in ',\n"'):
                    raise ValueError("Unsupported state path")
            with (
                Broker(bridge / "proxy", policy) as broker,
                serving(broker),
                (
                    tempfile.TemporaryDirectory(dir=self.state)
                    if live_tools
                    else contextlib.nullcontext()
                ) as tools,
                (
                    self.devcontainer.container(self, bridge, profile, env_file, mounts)
                    if self.devcontainer
                    else self.container(
                        bridge, allowed, profile, env_file, mounts, tools
                    )
                ) as cid,
                grant_directory(self.state / cid) as folder,
                GitHub(bridge / "github", folder, policy) as gh,
                serving(gh),
                address(folder) as path,
                Control(path, policy) as control,
                serving(control),
                relay.control(folder, bridge) as tcp,
                serving(tcp),
                archive_proxy(folder, policy) if tools else contextlib.nullcontext(),
            ):
                if self.devcontainer:
                    (folder / "devcontainer").touch()
                if tools:
                    image = podman("container", "inspect", "-f", "{{.Image}}", cid)
                    (folder / "live").write_text(f"{image}\n{tools}")
                yield cid, broker

    @contextlib.contextmanager
    def container(
        self,
        bridge: Path,
        allowed: set[str] | None,
        profile: Path | None,
        env_file: Path | None,
        mounts: tuple[tuple[Path, bool], ...],
        tools: str | None = None,
    ):
        image = workspace_image(self.image)
        sentinel = self.state / "host-only"
        sentinel.touch()
        control = "allow" if destination("pypi.org:443", allowed) else "deny"
        binds = extra_mounts(mounts, self.project, profile, env_file)
        binds.extend(provider_mounts(profile, self.project, env_file))
        extra: list[str] = []
        if tools:
            binds.append((Path(tools), "/opt/live-bin", False))
            info = json.loads(podman("image", "inspect", image))[0]
            if info.get("Architecture") != "amd64":
                raise ValueError("Live tools currently require an amd64 image")
            env: list[str] = info["Config"]["Env"]
            paths = [item for item in env if item.startswith("PATH=")]
            if len(paths) != 1 or paths[0] == "PATH=":
                raise ValueError("Expected one image PATH")
            path = paths[0]
            extra.extend(["-e", path + ":/opt/live-bin"])
        for source, dest, rw in binds:
            mode = "rw" if rw else "ro"
            extra.extend(
                [
                    "--mount",
                    f"type=bind,src={source},dst={dest},{mode},bind-nonrecursive",
                ]
            )
        cid = podman(
            "create",
            "--name",
            self.name,
            *HARDENING,
            "--userns=keep-id:uid=1000,gid=1000",
            "--user=1000:1000",
            "-e",
            "HOME=/root",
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
            f"T3_POD_SENTINEL={sentinel}",
            "-e",
            f"T3_POD_PYPI={control}",
            "-e",
            f"T3_POD_SHARED={int(profile is not None)}",
            "-e",
            f"T3_POD_ENV={int(env_file is not None)}",
            *extra,
            image,
        )
        try:
            validate(
                json.loads(podman("container", "inspect", cid))[0],
                self.project,
                bridge,
                self.volume,
                image,
                binds,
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
