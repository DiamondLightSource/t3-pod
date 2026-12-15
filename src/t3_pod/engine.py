"""Podman wrapper for the devcontainer CLI. Only a validated container runs.

The CLI calls this as its --docker-path. ``run`` becomes create, inspect,
validate and start. The first exec into the container starts the in-container
relays to the host brokers, so every lifecycle hook already sees the proxy.
"""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

LABEL = "io.github.diamondlightsource.t3-pod"
RUN = ["run", "--sig-proxy=false", "-a", "STDOUT", "-a", "STDERR"]
# Read-only queries, plus the host-side build and pull the user approved.
PASSTHROUGH = ("-v", "version", "ps", "inspect", "events", "info", "build", "pull")
# The t3-pod image's own loader runs its socat and curl in any glibc image.
LOADER = (
    "/t3pod/lib64/ld-linux-x86-64.so.2",
    "--library-path",
    "/t3pod/usr/lib/x86_64-linux-gnu",
)
SOCAT = (*LOADER, "/t3pod/usr/bin/socat")
RELAYS = ((8181, "/egress/proxy"), (8182, "/egress/github"))
# Root mode, the default. SETFCAP lets root map uid 0 in Codex's bubblewrap
# namespace (RHEL 8 backported that rule); the other five are the minimum for
# apt-get install.
CAPS = ("CHOWN", "DAC_OVERRIDE", "FOWNER", "SETUID", "SETGID", "SETFCAP")
# --strict: with these the CLI skips patching /etc/environment and
# /etc/profile, which a read-only root filesystem refuses.
MARKERS = (
    "/var/devcontainer/.patchEtcEnvironmentMarker",
    "/var/devcontainer/.patchEtcProfileMarker",
)


def podman(*args: str) -> str:
    return subprocess.check_output(["podman", *args], text=True).strip()


def mount_key(mount: dict[str, Any]) -> tuple[str, str, str, bool]:
    kind = mount["Type"]
    if kind == "volume":
        source = mount["Name"]
    elif kind == "bind":
        source = str(Path(mount["Source"]).resolve())
    else:
        source = mount["Source"]
    return (mount["Destination"], kind, source, mount["RW"])


def check(info: dict[str, Any], expected: dict[str, Any]) -> None:
    """Refuse anything outside the hardening and the approved mounts."""
    host = info["HostConfig"]
    config = info["Config"]
    labels: dict[str, str] = config.get("Labels") or {}
    options = {o for opt in host["SecurityOpt"] or () for o in opt.split(",")}
    maps: dict[str, list[str]] = host.get("IDMappings") or {}
    caps = {"CAP_" + c for c in CAPS}
    if expected["root"]:
        # Root in the default rootless mapping is the host user. Podman lists
        # only capabilities outside its defaults in CapAdd.
        user = (
            config["User"] in ("", "root", "0", "0:0")
            and host["UsernsMode"] == ""
            and not maps
            and not host["ReadonlyRootfs"]
            and set(host["CapAdd"] or ()) <= caps
            and set(info["EffectiveCaps"] or ()) == caps
            and set(info["BoundingCaps"] or ()) == caps
            and not host.get("Tmpfs")
        )
    else:
        # --strict: keep-id maps the host user to uid and gid 1000.
        user = (
            config["User"] == "1000:1000"
            and "1000:0:1" in (maps.get("UidMap") or ())
            and "1000:0:1" in (maps.get("GidMap") or ())
            and host["ReadonlyRootfs"]
            and not host["CapAdd"]
            and not info["EffectiveCaps"]
            and not info["BoundingCaps"]
            and set(host.get("Tmpfs") or {}) == {expected["home"], "/var/devcontainer"}
        )
    if not (
        user
        and info["Name"] == expected["name"]
        and labels.get(LABEL) == expected["name"]
        and "devcontainer.metadata" in labels
        and host["NetworkMode"] == "none"
        and host["PidMode"] == "private"
        and host["IpcMode"] == "private"
        and not host["Privileged"]
        and not host["Devices"]
        # The CLI adds its own label=disable, which Podman joins with ours.
        and options == {"no-new-privileges", "label=disable"}
    ):
        raise ValueError("Unsafe devcontainer configuration")
    allowed = {tuple(m) for m in expected["mounts"]}
    actual = {mount_key(m) for m in info["Mounts"]}
    if len(info["Mounts"]) != len(allowed) or actual != allowed:
        unexpected = sorted(m[0] for m in actual - allowed)
        missing = sorted(m[0] for m in allowed - actual)
        raise ValueError(
            f"Unexpected devcontainer mounts {unexpected}, missing {missing}"
        )


def verify(folder: Path, cid: str) -> str:
    info = json.loads(podman("container", "inspect", cid))[0]
    check(info, json.loads((folder / "expected.json").read_text()))
    (folder / "checked").write_text(info["Id"])
    return info["Id"]


def bootstrap(cid: str, expected: dict[str, Any]) -> None:
    for port, socket in RELAYS:
        listen = f"TCP-LISTEN:{port},bind=127.0.0.1,reuseaddr,fork"
        podman("exec", "-d", cid, *SOCAT, listen, f"UNIX-CONNECT:{socket}")
    if not expected["root"]:
        podman("exec", cid, "touch", *MARKERS)
        bridge(cid, expected["home"])


# python-copier-template images wire their shell setup for root only. Give
# the uid-1000 user a copy and the same hooks in its own rc files.
HOOKS = r"""
mkdir -p ~/terminal-config
tar -x -C ~/terminal-config -f -
sed -i "s#/root/terminal-config#$HOME/terminal-config#g" \
    ~/terminal-config/ensure-user-terminal-config.sh
for rc in bashrc zshrc; do
    printf '\n%s\n%s\n' "$HOME/terminal-config/ensure-user-terminal-config.sh" \
        "source \${USER_TERMINAL_CONFIG}/$rc" >> ~/.$rc
done
"""


def bridge(cid: str, home: str) -> None:
    """Copy root's terminal-config through a pipe; root can read its home."""
    config = "/root/terminal-config"
    # stdin and stdout belong to the CLI exec that this call precedes.
    probe = ["podman", "exec", "-u", "0", cid, "test", "-f"]
    script = f"{config}/ensure-user-terminal-config.sh"
    found = subprocess.run(
        [*probe, script], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL
    )
    if found.returncode:
        return
    pack = subprocess.Popen(
        ["podman", "exec", "-u", "0", cid, "tar", "-c", "-C", config, "."],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
    )
    assert pack.stdout
    with pack.stdout:
        unpack = subprocess.run(
            ["podman", "exec", "-i", "-e", f"HOME={home}", cid, "sh", "-ec", HOOKS],
            stdin=pack.stdout,
            stdout=subprocess.DEVNULL,
        )
    if pack.wait() or unpack.returncode:
        raise ValueError("Cannot copy the image's terminal-config for its user")


def exec_target(args: list[str], user: str) -> str:
    """Return the container of an exec using only the flags CLI 0.92 emits."""
    i = 1
    while i < len(args) and args[i] in ("-i", "-t", "-u", "-e", "-w"):
        if args[i] in ("-u", "-e", "-w"):
            i += 1
            if i == len(args):
                break
            if args[i - 1] == "-u" and args[i] != user:
                raise ValueError(f"Exec as {args[i]!r} refused")
        i += 1
    if i >= len(args):
        raise ValueError("Exec without a container")
    return args[i]


def guarded(folder: Path, args: list[str]) -> list[str]:
    """Return the Podman arguments to run, or raise to refuse the call."""
    if args[: len(RUN)] == RUN:
        # Keep the CLI's labels, mounts and keep-alive command. It waits for
        # a start event and expects this process to attach.
        cid = verify(folder, podman("create", *args[len(RUN) :]))
        return ["start", "--attach", "--sig-proxy=false", cid]
    command = args[0] if args else ""
    if command == "start" and len(args) == 2:
        # The CLI restarts an existing container found by its label.
        verify(folder, args[1])
        return args
    if command == "exec":
        checked = folder / "checked"
        expected = json.loads((folder / "expected.json").read_text())
        target = exec_target(args, expected["user"])
        if not checked.exists() or target != checked.read_text():
            raise ValueError("Exec into an unvalidated container")
        started = folder / "relays"
        if not started.exists():
            bootstrap(target, expected)
            started.touch()
        return args
    if command in PASSTHROUGH or args == ["buildx", "version"]:
        return args
    raise ValueError(f"Unexpected devcontainer CLI call: podman {command}")


def script(folder: Path) -> Path:
    """Write the --docker-path script. It must not live in noexec /tmp."""
    root = Path(__file__).resolve().parent.parent
    code = (
        f"import sys; sys.path.insert(0, {str(root)!r}); "
        "from t3_pod.engine import main; main(sys.argv[1:])"
    )
    path = folder / "podman"
    command = shlex.join([sys.executable, "-I", "-c", code, str(folder)])
    path.write_text(f'#!/bin/sh\nexec {command} "$@"\n')
    path.chmod(0o700)
    return path


def main(argv: list[str]) -> None:
    folder = Path(argv[0])
    try:
        args = guarded(folder, argv[1:])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        (folder / "refusal").write_text(str(error))
        print(f"t3-pod: {error}", file=sys.stderr)
        sys.exit(1)
    os.execvp("podman", ["podman", *args])
