"""The two runtime profiles, shared by the dedicated image and devcontainers.

Default: root in the default rootless mapping, which is the host user, with a
writable root filesystem, six capabilities and apt, kept between launches.
``--strict``: uid 1000 mapped to the host user by keep-id, a read-only root and
no capabilities, removed at exit.
"""

import json
import platform
import subprocess
from pathlib import Path
from typing import Any

# SETFCAP lets root map uid 0 in Codex's bubblewrap namespace (RHEL 8
# backported that rule). The other five are the minimum for apt-get install.
CAPS = ("CHOWN", "DAC_OVERRIDE", "FOWNER", "SETUID", "SETGID", "SETFCAP")
# The t3-pod image's own loader runs its tools in any glibc image.
ARM = platform.machine() == "aarch64"
LOADER = (
    "/t3pod/lib/ld-linux-aarch64.so.1" if ARM else "/t3pod/lib64/ld-linux-x86-64.so.2",
    "--library-path",
    f"/t3pod/usr/lib/{'aarch64' if ARM else 'x86_64'}-linux-gnu",
)
LOOPBACK = "127.0.0.1,localhost,::1"
# Podman 4.9 warns that it cannot find the /t3pod image mount when it
# inspects a container that has never started. The mount is there.
QUIET = ("--log-level=error",)
BASE = (
    "--pull=never",
    "--network=none",
    "--ipc=private",
    "--cap-drop=all",
    "--security-opt=no-new-privileges",
    # SELinux denies container_t connecting to the host broker sockets.
    "--security-opt=label=disable",
    "--http-proxy=false",
    "-e",
    "HTTPS_PROXY=http://127.0.0.1:8181",
    "-e",
    "https_proxy=http://127.0.0.1:8181",
    "-e",
    "NODE_USE_ENV_PROXY=1",
    # Claude Code sends plain http:// requests through HTTPS_PROXY too. Without
    # these, T3's own MCP server on loopback gets the broker's 403.
    "-e",
    f"NO_PROXY={LOOPBACK}",
    "-e",
    f"no_proxy={LOOPBACK}",
)


def seccomp_profile() -> str:
    """The host's own Podman seccomp profile, with chroot always allowed.

    Chrome's sandbox calls chroot in its own user namespace. Podman allows the
    call only with CAP_SYS_CHROOT in the container, which neither profile has.
    The kernel still requires that capability in the caller's user namespace.
    """
    source = subprocess.check_output(
        ["podman", "info", "--format", "{{.Host.Security.SECCOMPProfilePath}}"],
        text=True,
    ).strip()
    if not source:
        raise ValueError("Podman has no seccomp profile. Install containers-common.")
    profile = json.loads(Path(source).read_text())
    for rule in profile["syscalls"]:
        rule["names"] = [name for name in rule["names"] if name != "chroot"]
    rules = [rule for rule in profile["syscalls"] if rule["names"]]
    allow = {"names": ["chroot"], "action": "SCMP_ACT_ALLOW"}
    return json.dumps(profile | {"syscalls": [*rules, allow]})


def run_args(strict: bool, seccomp: Path | None = None) -> list[str]:
    """Podman options that check() expects for the profile."""
    base = [*BASE, f"--security-opt=seccomp={seccomp}"] if seccomp else BASE
    if strict:
        return [
            *base,
            "--read-only",
            "--userns=keep-id:uid=1000,gid=1000",
            "--user=1000:1000",
        ]
    # Claude Code refuses full access as root outside a sandbox.
    return [
        *base,
        "--user=0:0",
        "--cap-add=" + ",".join(CAPS),
        "-e",
        "IS_SANDBOX=1",
    ]


def check(
    info: dict[str, Any], strict: bool, tmpfs: set[str], seccomp: Path | None = None
) -> bool:
    """Whether an inspected container has exactly the profile's hardening."""
    host = info["HostConfig"]
    config = info["Config"]
    maps: dict[str, list[str]] = host.get("IDMappings") or {}
    options = {o for opt in host["SecurityOpt"] or () for o in opt.split(",")}
    if strict:
        caps: set[str] = set()
        user = (
            config["User"] == "1000:1000"
            and "1000:0:1" in (maps.get("UidMap") or ())
            and "1000:0:1" in (maps.get("GidMap") or ())
        )
    else:
        # Podman lists only capabilities outside its defaults in CapAdd.
        caps = {"CAP_" + c for c in CAPS}
        user = (
            config["User"] in ("root", "0", "0:0")
            and host["UsernsMode"] == ""
            and not maps
        )
    return bool(
        user
        and host["ReadonlyRootfs"] == strict
        and set(host["CapAdd"] or ()) <= caps
        and set(info["EffectiveCaps"] or ()) == caps
        and set(info["BoundingCaps"] or ()) == caps
        and set(host.get("Tmpfs") or {}) == tmpfs
        and host["NetworkMode"] == "none"
        and host["PidMode"] == "private"
        and host["IpcMode"] == "private"
        and not host["Privileged"]
        and not host["Devices"]
        # The devcontainer CLI adds its own label=disable, joined with ours.
        and options
        == {"no-new-privileges", "label=disable"}
        | ({f"seccomp={seccomp}"} if seccomp else set())
    )


def mounts(info: dict[str, Any]) -> list[dict[str, Any]]:
    """The container's mounts. After a first start Podman 4.9 also lists an
    image mount's overlay, in the container's own storage, as a bind mount at
    the same destination: leave out exactly that."""
    images = {m["Destination"] for m in info["Mounts"] if m["Type"] == "image"}
    own = f"/overlay-containers/{info['Id']}/userdata/overlay/"
    return [
        m
        for m in info["Mounts"]
        if not (
            m["Type"] == "bind" and m["Destination"] in images and own in m["Source"]
        )
    ]


def check_mounts(info: dict[str, Any], expected: set[tuple[Any, ...]]) -> None:
    """Refuse anything but exactly the expected (target, type, source, rw)."""

    def source(mount: dict[str, Any]) -> str:
        if mount["Type"] == "volume":
            return mount["Name"]
        if mount["Type"] == "bind":
            return str(Path(mount["Source"]).resolve())
        return mount["Source"]

    found = mounts(info)
    actual = {(m["Destination"], m["Type"], source(m), m["RW"]) for m in found}
    if len(found) != len(expected) or actual != expected:
        unexpected = sorted(m[0] for m in actual - expected)
        missing = sorted(m[0] for m in expected - actual)
        raise ValueError(f"Unexpected container mounts {unexpected}, missing {missing}")


# Default profile, at each start: apt reaches the archives over HTTPS through
# the CONNECT broker. Installed packages last as long as the container.
APT_SETUP = r"""set -eu
hosts='(archive|security)\.ubuntu\.com|ppa\.launchpadcontent\.net'
for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.list \
    /etc/apt/sources.list.d/*.sources; do
    if [ -f "$f" ]; then sed -i -E "s#http://($hosts)/#https://\1/#g" "$f"; fi
done
echo 'Acquire::https::Proxy "http://127.0.0.1:8181/";' > /etc/apt/apt.conf.d/99t3-pod
"""


def apt(cid: str) -> None:
    subprocess.run(
        ["podman", "exec", "-u", "0", cid, "sh", "-c", APT_SETUP],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        check=True,
    )


def ready(cid: str) -> bool:
    """Wait for T3, with the image's curl from the read-only /t3pod mount."""
    return not subprocess.run(
        [
            *("podman", "exec", cid, *LOADER, "/t3pod/usr/bin/curl", "-fs"),
            *("--retry", "30", "--retry-connrefused", "--retry-delay", "1"),
            *("--max-time", "4", "-o", "/dev/null", "http://127.0.0.1:3773/"),
        ],
        stdin=subprocess.DEVNULL,
    ).returncode
