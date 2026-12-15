"""Launch options remembered per project, and host-wide defaults.

A project's last launch options live in its host state folder, out of the
agent's reach. A launch without launch options reuses them; any launch
option replaces them all. ``~/.config/t3-pod/config.toml`` adds list options
to every launch.
"""

import argparse
import dataclasses
import json
import sys
import tomllib
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional, cast

from . import relay
from .proxy import parse_allowed

if TYPE_CHECKING:
    from .runtime import Workspace

# Host-wide defaults are lists, added to each launch's own.
DEFAULTS = ("allow", "allow_ip", "mount", "mount_rw", "gh_auth")
RECORD = "options.json"


@dataclasses.dataclass
class LaunchOptions:
    allow: list[str] | None = None
    allow_ip: list[str] = dataclasses.field(default_factory=list[str])
    mount: list[str] = dataclasses.field(default_factory=list[str])
    mount_rw: list[str] = dataclasses.field(default_factory=list[str])
    gh_auth: list[str] = dataclasses.field(default_factory=list[str])
    devcontainer: bool | None = None  # None asks
    strict: bool = False
    writable_parent: bool = False
    isolated: bool = False
    config_profile: str | None = None
    env_file: str | None = None
    no_env_file: bool = False
    no_gh_auth: bool = False
    # Whether these came from the saved options, and the project's own
    # options without the host-wide defaults: what a launch saves.
    saved: bool = dataclasses.field(default=False, compare=False)
    own: Optional["LaunchOptions"] = dataclasses.field(default=None, compare=False)


NAMES = [f.name for f in dataclasses.fields(LaunchOptions) if f.compare]


def from_flags(opts: argparse.Namespace) -> LaunchOptions:
    values: dict[str, Any] = {}
    for name in NAMES:
        value: Any = getattr(opts, name, None)
        if isinstance(value, list):
            value = [str(v) for v in cast(list[object], value)]
        if value not in (None, False, []):
            values[name] = str(value) if isinstance(value, Path) else value
    if getattr(opts, "dedicated", False):
        values["devcontainer"] = False
    return LaunchOptions(**values)


def normalize(options: LaunchOptions) -> LaunchOptions:
    def paths(values: list[str]) -> list[str]:
        return list(dict.fromkeys(str(Path(v).expanduser().absolute()) for v in values))

    allow = parse_allowed(options.allow)
    env = options.env_file
    return dataclasses.replace(
        options,
        allow=None if allow is None else sorted(allow),
        allow_ip=list(dict.fromkeys(map(relay.key, options.allow_ip))),
        mount=paths(options.mount),
        mount_rw=paths(options.mount_rw),
        gh_auth=list(dict.fromkeys(options.gh_auth)),
        env_file=None if env is None else paths([env])[0],
    )


def defaults() -> dict[str, list[str]]:
    path = Path.home() / ".config/t3-pod/config.toml"
    if not path.exists():
        return {}
    values: dict[str, list[str]] = {}
    for key, value in tomllib.loads(path.read_text()).items():
        name = key.replace("-", "_")
        if (
            name not in DEFAULTS
            or not isinstance(value, list)
            or not all(isinstance(v, str) for v in value)  # pyright: ignore[reportUnknownVariableType]
        ):
            keys = ", ".join(k.replace("_", "-") for k in DEFAULTS)
            raise ValueError(f"{path}: expected string lists for {keys}, not {key!r}")
        values[name] = value
    return values


def merge(own: LaunchOptions, extra: dict[str, list[str]]) -> LaunchOptions:
    merged = dataclasses.replace(own)
    for name, values in extra.items():
        setattr(merged, name, [*values, *(getattr(own, name) or [])])
    return normalize(merged)


def load(workspace: "Workspace") -> dict[str, Any] | None:
    path = workspace.state / RECORD
    return json.loads(path.read_text()) if path.exists() else None


def save(workspace: "Workspace", own: LaunchOptions, approved: list[str]) -> None:
    options = {name: getattr(own, name) for name in NAMES}
    record = {"options": options, "approved": approved}
    (workspace.state / RECORD).write_text(json.dumps(record))


def resolve_launch(opts: argparse.Namespace, workspace: "Workspace") -> LaunchOptions:
    """The launch flags, or without any the project's saved options, plus the
    host-wide defaults."""
    given = from_flags(opts)
    record = load(workspace)
    saved = given == LaunchOptions() and record is not None
    if saved and record:
        stored = record["options"]
        given = LaunchOptions(**{k: v for k, v in stored.items() if k in NAMES})
    own = normalize(given)
    options = merge(own, defaults())
    options.saved = saved
    options.own = own
    return options


def access(options: LaunchOptions) -> list[str]:
    """What widens the agent's access, approved once per change."""
    hosts = options.allow
    shown = "public IPv4 hosts" if hosts is None else ", ".join(hosts) or "none"
    lines = [f"HTTPS destinations: {shown}"]
    lines += [f"TCP to {value}" for value in options.allow_ip]
    lines += [f"Writable mount {value!r}" for value in options.mount_rw]
    lines += [f"GitHub grant {value}" for value in options.gh_auth]
    if options.writable_parent:
        lines.append("Writable devcontainer parent workspace")
    return lines


def confirm(workspace: "Workspace", options: LaunchOptions, yes: bool) -> bool:
    """Ask unless approved, or the access is as last approved, then save."""
    summary = access(options)
    record = load(workspace) or {}
    if yes or record.get("approved") == summary:
        if not yes:
            print("Access as last approved for this project.")
    else:
        if record:
            print("Access changed since the last approved launch.")
        if input("Start with agent write access? [y/N] ").lower() not in ("y", "yes"):
            return False
    # Remember the devcontainer answer too.
    own = dataclasses.replace(options.own or options, devcontainer=options.devcontainer)
    options.own = own
    save(workspace, own, summary)
    return True


def keep(
    workspace: "Workspace",
    options: LaunchOptions,
    allow: set[str] | None,
    allow_ip: list[str],
    gh_auth: list[str],
) -> None:
    """Offer to save grants changed during the session for the next launch."""
    live: dict[str, Any] = {
        "allow": None if allow is None else sorted(allow),
        "allow_ip": sorted(allow_ip),
        "gh_auth": sorted(gh_auth),
    }
    before = {name: getattr(options, name) for name in live}
    before = {k: v if v is None else sorted(v) for k, v in before.items()}
    if live == before or not sys.stdin.isatty():
        return
    own = dataclasses.replace(options.own or options, **live)
    summary = access(merge(own, defaults()))
    print("Grants changed during this session:", *summary, sep="\n  ")
    if input("Keep these for next time? [y/N] ").lower() in ("y", "yes"):
        save(workspace, own, summary)
