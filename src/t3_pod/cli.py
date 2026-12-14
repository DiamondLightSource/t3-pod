"""Host command for a dedicated local T3 workspace."""

import argparse
import os
import signal
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__, window
from .endpoint import Endpoint
from .github import grant_options, grant_readonly, manage, manage_profiles
from .pairing import browser_url
from .proxy import destination
from .runtime import (
    IMAGE,
    VERSION_LABEL,
    Workspace,
    extra_mounts,
    podman,
    profile_path,
    pull_image,
    workspace_image,
)


def open_window(workspace: Workspace) -> int:
    endpoint = Endpoint(workspace.current())
    profile = workspace.state / "browser"
    profile.mkdir(mode=0o700, exist_ok=True)
    if window.window_open(profile):
        raise ValueError("Window already open")
    browser = window.find_browser(os.environ)
    if not browser:
        raise ValueError("Install Chrome or Chromium, or use t3-pod shell")
    window.check()
    window.restrict(profile)
    with window.Confined(3773, endpoint.connect) as confined:
        command = window.browser_command(browser, profile, 3773)
        command[-1] = "--app=" + browser_url(endpoint, profile)

        # Let Confined.run reap Chrome and its process group on shell exit.
        def terminate(_signum: int, _frame: object) -> None:
            raise SystemExit(0)

        signal.signal(signal.SIGTERM, terminate)
        signal.signal(signal.SIGHUP, terminate)
        return confined.run(command, quiet=True, until=endpoint.changed)


def launch(
    workspace: Workspace,
    allowed: set[str] | None,
    desktop: bool,
    auto_auth: bool,
    profile: Path | None,
    env_file: Path | None,
    mounts: tuple[tuple[Path, bool], ...],
) -> int:
    with workspace.session(allowed, profile, env_file, mounts) as (cid, _):
        if auto_auth:
            grant_readonly(workspace.state, cid)
        proc = None
        if desktop:
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-I",
                    str(Path(__file__).with_name("__main__.py")),
                    "window",
                    "--project",
                    str(workspace.project),
                ],
                start_new_session=True,
            )
        print("T3 is ready. Run verify-sandbox here. Exit this shell to stop.")
        try:
            return subprocess.call(
                ["podman", "exec", "-it", cid, "bash", "--noprofile", "--norc"]
            )
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                proc.wait()


def parse_allowed(values: list[str] | None) -> set[str] | None:
    if values is None:
        return None
    rules = {v.lower() for v in values}
    for rule in rules:
        if not destination(rule.removeprefix("*.") + ":443", None):
            raise ValueError(f"Invalid domain rule: {rule!r}")
    return rules


def mount_path(value: str) -> Path:
    if not value:
        raise argparse.ArgumentTypeError("Specify a non-empty mount path")
    return Path(value)


def main(args: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if args is None else args)
    auth = args[:1] == ["gh-auth"]
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=auth)
    parser.add_argument("-v", "--version", action="version", version=__version__)
    parser.add_argument(
        "--project",
        type=Path,
        default=Path.cwd(),
        help="trusted directory to mount read/write (default: current directory)",
    )
    if auth:
        parser.prog += " gh-auth"
        parser.set_defaults(command="gh-auth", allow=None)
        grant_options(parser)
        opts = parser.parse_args(args[1:])
        action = (
            opts.add
            or opts.status
            or opts.delete is not None
            or opts.list
            or opts.clear
            or opts.remove is not None
        )
        if bool(opts.profiles) == bool(action):
            parser.error("provide profile names or one management action")
    else:
        parser.add_argument(
            "command",
            nargs="?",
            default="start",
            choices=[
                "start",
                "shell",
                "build",
                "pull",
                "window",
                "verify",
                "stop",
                "gh-auth",
            ],
        )
        parser.add_argument(
            "--allow",
            nargs="+",
            metavar="DOMAIN",
            help="restrict HTTPS tunnels to these names or *.suffix rules",
        )
        parser.add_argument(
            "-y",
            "--yes",
            action="store_true",
            help="approve all mounts without prompting",
        )
        parser.add_argument(
            "--no-gh-auth",
            action="store_true",
            help="skip the automatic read-only GitHub grant",
        )
        for flag, access in (("--mount", "read-only"), ("--mount-rw", "read/write")):
            parser.add_argument(
                flag,
                action="append",
                default=[],
                type=mount_path,
                metavar="PATH",
                help=f"mount a file or directory {access} at /mnt/<name> (repeatable)",
            )
        profiles = parser.add_mutually_exclusive_group()
        profiles.add_argument(
            "--isolated",
            action="store_true",
            help="use temporary provider homes without terminal-config or its .env",
        )
        profiles.add_argument(
            "--config-profile",
            metavar="NAME",
            help="use a separate persistent provider profile",
        )
        env = parser.add_mutually_exclusive_group()
        env.add_argument(
            "--env-file",
            type=Path,
            metavar="PATH",
            help="mount PATH read-only instead of the profile .env",
        )
        env.add_argument(
            "--no-env-file", action="store_true", help="skip the optional profile .env"
        )
        opts = parser.parse_args(args)
        if (
            opts.isolated
            or opts.config_profile is not None
            or opts.no_env_file
            or opts.env_file is not None
        ) and opts.command not in (
            "start",
            "shell",
        ):
            parser.error("provider options apply at launch only")
        if opts.command == "gh-auth":
            parser.error("put gh-auth before --project")
        if (opts.mount or opts.mount_rw) and opts.command not in ("shell", "start"):
            parser.error("mount options apply at launch only")
        if opts.allow and opts.command not in ("shell", "start"):
            parser.error("--allow applies only when starting a workspace")
    os.umask(0o077)
    try:
        if auth and (opts.status or opts.add or opts.delete is not None):
            manage_profiles(opts)
            return 0
        if os.environ.get("CONTAINER_HOST") or os.environ.get("CONTAINER_CONNECTION"):
            parser.error("Use local Podman")
        if podman("info", "--format", "{{.Host.Security.Rootless}}") != "true":
            raise ValueError("Use rootless Podman")
        if opts.command == "build":
            subprocess.run(
                [
                    "podman",
                    "build",
                    "--label",
                    f"{VERSION_LABEL}={__version__}",
                    "-t",
                    IMAGE,
                    str(Path(__file__).with_name("image")),
                ],
                check=True,
            )
            workspace_image()
            return 0
        if opts.command == "pull":
            pull_image()
            return 0
        workspace = Workspace(opts.project)
        if opts.command == "gh-auth":
            manage(workspace.state, workspace.current(), opts)
            return 0
        if opts.command == "window":
            return open_window(workspace)
        if opts.command == "stop":
            podman("stop", "-t", "5", workspace.current())
            return 0
        if opts.command == "verify":
            return subprocess.call(
                ["podman", "exec", workspace.current(), "/usr/local/bin/verify-sandbox"]
            )
        allowed = parse_allowed(opts.allow)
        print(f"Writable project including Git metadata: {str(workspace.project)!r}")
        print(
            "HTTPS destinations:", sorted(allowed) if allowed else "public IPv4 hosts"
        )
        profile = None if opts.isolated else profile_path(opts.config_profile)
        if profile:
            print(
                f"Shared writable provider credentials, settings and history: {profile}"
            )
        else:
            print("Temporary provider homes. Project and T3 state still persist.")
        env_file = None
        if opts.env_file is not None:
            env_file = opts.env_file.expanduser().absolute()
        elif profile and not opts.no_env_file and (profile / ".env").exists():
            env_file = profile / ".env"
        if env_file:
            print(f"All values in {env_file} are readable in the workspace.")
        requests = tuple(
            (path, writable)
            for paths, writable in ((opts.mount, False), (opts.mount_rw, True))
            for path in paths
        )
        binds = extra_mounts(requests, workspace.project, profile, env_file)
        for source, target, writable in binds:
            access = "read/write" if writable else "read-only"
            print(f"Mount {str(source)!r} -> {target!r} ({access})")
        auto_auth = not opts.no_gh_auth and any(
            destination(host + ":443", allowed)
            for host in ("github.com", "api.github.com")
        )
        if auto_auth:
            print("GitHub reads will use the readonly profile if available.")
        if not opts.yes and input(
            "Start with agent write access? [y/N] "
        ).lower() not in ("y", "yes"):
            return 1
        return launch(
            workspace,
            allowed,
            opts.command == "start",
            auto_auth,
            profile,
            env_file,
            mounts=tuple((src, rw) for src, _, rw in binds),
        )
    except (
        OSError,
        ValueError,
        subprocess.SubprocessError,
        window.BrowserError,
        EOFError,
    ) as error:
        print(f"t3-pod: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
