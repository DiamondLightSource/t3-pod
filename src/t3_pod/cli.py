"""Host command for a dedicated local T3 workspace."""

import argparse
import contextlib
import dataclasses
import io
import os
import shlex
import signal
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from . import __version__, control, devcontainer, engine, links, relay, window
from .endpoint import Endpoint
from .github import (
    active_profiles,
    grant_options,
    grant_readonly,
    manage,
    manage_profiles,
)
from .github import grant as grant_profiles
from .pairing import browser_url
from .proxy import destination, parse_allowed
from .runtime import (
    IMAGE,
    VERSION_LABEL,
    Workspace,
    extra_mounts,
    podman,
    profile_path,
    workspace_image,
)
from .settings import LaunchOptions, confirm, keep, resolve_launch
from .settings import access as access_summary


def open_window(workspace: Workspace) -> int:
    cid = workspace.current()
    log = None
    if (workspace.state / cid / "devcontainer").exists():
        log = workspace.state / "t3.log"
    endpoint = Endpoint(cid)
    profile = workspace.state / "browser"
    profile.mkdir(mode=0o700, exist_ok=True)
    if window.window_open(profile):
        raise ValueError("Window already open")
    browser = window.find_browser(os.environ)
    if not browser:
        raise ValueError("Install Chrome or Chromium, or use t3-pod shell")
    window.check()
    window.restrict(profile)
    display = window.x_display(os.environ)
    with window.Confined(3773, endpoint.connect, display) as confined:
        command = window.browser_command(browser, profile, 3773)
        command[-1] = "--app=" + browser_url(endpoint, profile, log)

        # Let Confined.run reap Chrome and its process group on shell exit.
        def terminate(_signum: int, _frame: object) -> None:
            raise SystemExit(0)

        signal.signal(signal.SIGTERM, terminate)
        signal.signal(signal.SIGHUP, terminate)
        reason = None

        def ended() -> bool:
            nonlocal reason
            reason = endpoint.ended()
            return reason is not None

        control_pipe = links.configure(command)
        status = confined.run(command, quiet=True, until=ended, control=control_pipe)
    # Say why, or the window just vanishes.
    if reason:
        where = log or (None if endpoint.gone else f"podman logs {cid}")
        found = f". T3's log: {where}" if where else ""
        print(f"t3-pod: window closed: {reason}{found}", file=sys.stderr)
    elif status:
        print(f"t3-pod: the browser exited with status {status}", file=sys.stderr)
    return status


# Run in the pod by t3-pod claude, codex and exec. Their arguments follow.
PASSTHROUGH = ("claude", "codex", "exec")


def shell(project: str) -> list[str]:
    """bash with the user's settings and a [t3-pod <project>] prompt tag."""
    rc = (
        f"__t3_pod_tag={shlex.quote(f'[t3-pod {project}]')}\n"
        "[ -f ~/.bashrc ] && . ~/.bashrc\n"
        "PS1='\\[\\e[0;37m\\]${__t3_pod_tag}\\[\\e[0m\\] '\"$PS1\"\n"
    )
    return ["bash", "-c", 'exec bash --rcfile <(printf %s "$1") -i', "bash", rc]


def in_pod(workspace: Workspace, cid: str, command: list[str] | None) -> list[str]:
    """Run a command, or the tagged shell for None, in the validated
    container, in the project folder, as the profile's user with the
    devcontainer's environment."""
    command = command or shell(workspace.project.name)
    # Written by the wrapper before the session records the container.
    checked = workspace.state / "devcontainer/checked"
    if workspace.devcontainer or (checked.exists() and checked.read_text() == cid):
        plan = workspace.devcontainer or devcontainer.running(workspace)
        return plan.exec(*command)
    tty = ["-t"] if sys.stdin.isatty() else []
    return ["podman", "exec", "-i", *tty, cid, *command]


def attach(workspace: Workspace, command: list[str] | None) -> int:
    """Run a command in the running session from another terminal."""
    cid = workspace.current()
    with workspace.attached():
        return subprocess.call(in_pod(workspace, cid, command))


def release(workspace: Workspace) -> None:
    """Before the owner stops the session, warn about attached terminals."""
    count = workspace.terminals()
    if not count:
        return
    try:
        answer = input(
            f"Stopping the session cuts off {count} attached terminal(s). "
            "Stop now? [y/N] "
        )
    except EOFError:
        return
    if answer.lower() in ("y", "yes"):
        return
    print("Waiting for the attached terminals to exit. Ctrl-C stops now.")
    while workspace.terminals():
        time.sleep(1)


@dataclasses.dataclass
class Prepared:
    """A launch that the user approved, ready for launch()."""

    options: LaunchOptions
    allowed: set[str] | None
    tcp: tuple[relay.Grant, ...]
    profile: Path | None
    env_file: Path | None
    mounts: tuple[tuple[Path, bool], ...]
    auto_auth: bool
    context: list[str]  # Approved summary lines derived at launch.


def prepare(workspace: Workspace, opts: object, yes: bool) -> Prepared | None:
    """Resolve the launch options, show the launch summary and plan the
    container, then ask for approval unless unchanged. None if declined.

    ``opts`` is any object with the launch option attributes (see
    resolve_launch).
    """
    options = resolve_launch(opts, workspace)
    allowed = parse_allowed(options.allow)
    tcp = tuple(relay.parse(value) for value in options.allow_ip)
    workspace_image()  # Pull a missing release image before any prompt.
    workspace.strict = options.strict
    if devcontainer.config_file(workspace.project) is None and options.saved:
        options.devcontainer = None  # A saved choice for a removed config.
    if choose_devcontainer(workspace.project, options.devcontainer, yes):
        options.devcontainer = True
        workspace.devcontainer = devcontainer.plan(workspace, options.writable_parent)
        workspace.devcontainer.summary()
    else:
        if devcontainer.config_file(workspace.project) is not None:
            options.devcontainer = False  # Otherwise ask once there is one.
        print(f"Writable project including Git metadata: {str(workspace.project)!r}")
    if options.strict:
        print("Strict: uid 1000, read-only system, no capabilities or apt")
        if workspace.kept():
            print(
                "WARNING: --strict removes this project's kept container and "
                "everything installed in it"
            )
    else:
        print(
            "Root in the container (your account) with six capabilities and a "
            "writable system that is kept for the next launch: the agent can "
            "apt install and change system files. t3-pod reset discards it; "
            "--strict runs as uid 1000 with a read-only system."
        )
    print(
        "HTTPS destinations:",
        "public IPv4 hosts" if allowed is None else sorted(allowed),
    )
    for grant in tcp:
        ports = "" if grant.ports else " on all ports"
        print(f"TCP to {grant}{ports}, connected from this host")
    profile = None if options.isolated else profile_path(options.config_profile)
    if profile:
        print(f"Shared writable provider credentials, settings and history: {profile}")
    else:
        print("Temporary provider homes. Project and T3 state still persist.")
    env_file = None
    if options.env_file is not None:
        env_file = Path(options.env_file)
    elif profile and not options.no_env_file and (profile / ".env").exists():
        env_file = profile / ".env"
    if env_file:
        print(f"All values in {env_file} are readable in the workspace.")
    requests = tuple(
        (Path(path), writable)
        for paths, writable in ((options.mount, False), (options.mount_rw, True))
        for path in paths
    )
    dev = workspace.devcontainer
    writable = dev.workspace[0] if dev else workspace.project
    binds = extra_mounts(requests, writable, profile, env_file)
    for source, target, writable in binds:
        mode = "read/write" if writable else "read-only"
        print(f"Mount {str(source)!r} -> {target!r} ({mode})")
    auto_auth = not options.no_gh_auth and any(
        destination(host + ":443", allowed) for host in ("github.com", "api.github.com")
    )
    if auto_auth:
        print("GitHub reads will use the readonly profile if available.")
    for name in options.gh_auth:
        print(f"GitHub grant {name}, which may write")
    if dev:
        dev.approve(yes)
    context = [f"Provider profile {profile}" if profile else "Temporary provider homes"]
    if env_file:
        context.append(f"Environment file {env_file}")
    if dev:
        source, _, rw = dev.workspace
        mode = "read/write" if rw else "read-only"
        context.append(f"Devcontainer {dev.file}: workspace {source} {mode}")
        context += [
            f"Devcontainer mount {src} ({'read/write' if w else 'read-only'})"
            for src, _, w in dev.binds
        ]
    else:
        context.append("Dedicated image")
    if auto_auth:
        context.append("Automatic readonly GitHub grant")
    if not confirm(workspace, options, access_summary(options, context), yes):
        return None
    mounts = tuple((src, rw) for src, _, rw in binds)
    return Prepared(
        options, allowed, tcp, profile, env_file, mounts, auto_auth, context
    )


def launch(
    workspace: Workspace, prepared: Prepared, desktop: bool, command: list[str] | None
) -> int:
    """Run the session until its command exits, then offer to keep changed
    grants. Install the SIGHUP and SIGTERM handlers (stop) first."""
    p = prepared
    with workspace.session(p.allowed, p.profile, p.env_file, p.mounts, p.tcp) as (
        cid,
        broker,
        tcp,
    ):
        folder = workspace.state / cid
        if p.auto_auth:
            grant_readonly(workspace.state, cid)
        granted = True
        if p.options.gh_auth:
            try:
                grant_profiles(folder, p.options.gh_auth)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                granted = False
                names = ", ".join(p.options.gh_auth)
                print(
                    f"t3-pod: GitHub grants {names} not applied ({error}). Add a "
                    "missing profile with t3-pod gh-auth --add NAME.",
                    file=sys.stderr,
                )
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
        where = " in the devcontainer" if workspace.devcontainer else ""
        if command:
            print(
                f"T3 is ready{where}. The session stops when this command exits.",
                flush=True,
            )
        elif workspace.devcontainer:
            print("T3 is ready in the devcontainer. Exit this shell to stop.")
        else:
            print("T3 is ready. Run verify-sandbox here. Exit this shell to stop.")
        try:
            status = subprocess.call(in_pod(workspace, cid, command))
            release(workspace)
            # Not after a closed terminal or kill: stop() raises instead.
            profiles = set(active_profiles(folder))
            if p.auto_auth and "readonly" not in p.options.gh_auth:
                profiles.discard("readonly")
            rules = broker.policy.rules
            live: dict[str, list[str] | None] = {
                "allow": None if rules is None else sorted(rules),
                "allow_ip": list(tcp.grants),
                # Not offered as removed when the launch could not grant them.
                "gh_auth": sorted(profiles) if granted else p.options.gh_auth,
            }
            keep(workspace, p.options, live, p.context)
            return status
        finally:
            if proc is not None and proc.poll() is None:
                proc.terminate()
                proc.wait()


def stop(_signum: int, _frame: object) -> None:
    for number in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):
        signal.signal(number, signal.SIG_IGN)
    raise SystemExit(129)


def choose_devcontainer(project: Path, choice: bool | None, yes: bool) -> bool:
    """Offer the project's devcontainer unless a flag, saved choice or --yes
    decides."""
    if choice is False:
        return False
    if devcontainer.config_file(project) is None:
        if choice:
            raise ValueError(f"Missing {project / devcontainer.CONFIG}")
        return False
    if choice or yes:
        return True
    return input(
        "\n\nThis project has a devcontainer. Launch it with t3-pod hardening "
        "instead of the dedicated image? [Y/n] "
    ).lower() in ("", "y", "yes")


def split(
    parser: argparse.ArgumentParser, args: list[str]
) -> tuple[list[str], list[str]]:
    """Split the arguments after the claude, codex or exec command, which pass
    through unchanged. A word that t3-pod parses as an option value, as in
    --project codex, is not the command."""
    for i, arg in enumerate(args):
        if arg not in PASSTHROUGH:
            continue
        try:
            with (
                contextlib.redirect_stderr(io.StringIO()),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                head = parser.parse_known_args(args[: i + 1])[0]
        except SystemExit:
            continue
        if head.command == arg:
            return args[: i + 1], args[i + 1 :]
    return args, []


def mount_path(value: str) -> Path:
    if not value:
        raise argparse.ArgumentTypeError("Specify a non-empty mount path")
    return Path(value)


def main(args: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if args is None else args)
    auth = args[:1] == ["gh-auth"]
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=auth)
    rest: list[str] = []
    defaults: dict[str, object] = {}
    parser.add_argument("-v", "--version", action="version", version=__version__)
    parser.add_argument(
        "--project",
        type=Path,
        default=Path.cwd(),
        help="trusted directory to mount read/write (default: current directory)",
    )
    if args[:1] == ["https"]:
        parser.prog += " https"
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--set", nargs="+", metavar="DOMAIN", help="replace rules")
        group.add_argument(
            "--remove", nargs="+", metavar="DOMAIN", help="remove exact rules"
        )
        group.add_argument("--deny-all", action="store_true")
        group.add_argument("--reset", action="store_true", help="restore launch rules")
        group.add_argument("--list", action="store_true", help="show rules (default)")
        opts = parser.parse_args(args[1:])
        opts.command = "https"
    elif args[:1] == ["tcp"]:
        parser.prog += " tcp"
        parser.set_defaults(command="tcp")
        actions = parser.add_mutually_exclusive_group()
        actions.add_argument("--grant", metavar="HOST[:PORTS]")
        actions.add_argument("--revoke", metavar="HOST[:PORTS]")
        opts = parser.parse_args(args[1:])
    elif auth:
        parser.prog += " gh-auth"
        parser.set_defaults(command="gh-auth", allow=None)
        grant_options(parser)
        opts = parser.parse_args(args[1:])
        action = (
            opts.add
            or opts.saved
            or opts.delete is not None
            or opts.list
            or opts.clear
            or opts.remove is not None
        )
        if bool(opts.profiles) == bool(action):
            parser.error("provide profile names or one management action")
        if opts.grant and not (opts.profiles or opts.add):
            parser.error("--grant takes profile names or --add")
    else:
        parser.add_argument(
            "command",
            nargs="?",
            default="start",
            choices=[
                "start",
                "shell",
                *PASSTHROUGH,
                "build",
                "reset",
                "window",
                "verify",
                "stop",
                "https",
                "gh-auth",
                "tcp",
            ],
        )
        parser.add_argument(
            "--allow",
            nargs="+",
            metavar="DOMAIN",
            help="restrict HTTPS tunnels to these names or *.suffix rules",
        )
        parser.add_argument(
            "--allow-ip",
            action="append",
            default=[],
            metavar="HOST[:PORTS]",
            help="transparent TCP to an IPv4 address, CIDR or host name, "
            "optionally only these comma-separated ports (repeatable)",
        )
        parser.add_argument(
            "-y",
            "--yes",
            action="store_true",
            help="approve prompts, including a devcontainer's unchanged host code",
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
        image = parser.add_mutually_exclusive_group()
        image.add_argument(
            "--devcontainer",
            action="store_true",
            help="launch the project's .devcontainer/devcontainer.json without asking",
        )
        parser.add_argument(
            "--strict",
            action="store_true",
            help="run as uid 1000 with a read-only system and no capabilities or apt",
        )
        parser.add_argument(
            "--writable-parent",
            action="store_true",
            help="let the agent write a devcontainer's parent workspace mount",
        )
        image.add_argument(
            "--dedicated",
            action="store_true",
            help="use the dedicated t3-pod image without asking",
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
        defaults = vars(parser.parse_known_args([])[0])
        args, rest = split(parser, args)
        opts, extra = parser.parse_known_args(args)
        launching = ("start", "shell", *PASSTHROUGH)
        if opts.command == "exec":
            rest = rest[1:] if rest[:1] == ["--"] else rest
            if not rest:
                parser.error("usage: t3-pod exec -- COMMAND [ARGS...]")
        if opts.command in ("gh-auth", "https", "tcp"):
            parser.error(f"put {opts.command} before --project")
        if extra:
            parser.error("unrecognized arguments: " + " ".join(extra))
        if (
            opts.isolated
            or opts.config_profile is not None
            or opts.no_env_file
            or opts.env_file is not None
        ) and opts.command not in launching:
            parser.error("provider options apply at launch only")
        if (opts.mount or opts.mount_rw) and opts.command not in launching:
            parser.error("mount options apply at launch only")
        if opts.writable_parent and opts.dedicated:
            parser.error("--writable-parent applies to devcontainers only")
        if (
            opts.devcontainer or opts.strict or opts.dedicated or opts.writable_parent
        ) and opts.command not in launching:
            parser.error("image and profile options apply at launch only")
        if (opts.allow or opts.allow_ip) and opts.command not in launching:
            parser.error("--allow and --allow-ip apply only when starting a workspace")
    os.umask(0o077)
    try:
        if (
            auth
            and not opts.grant
            and (opts.saved or opts.add or opts.delete is not None)
        ):
            manage_profiles(opts)
            return 0
        if os.environ.get("CONTAINER_HOST") or os.environ.get("CONTAINER_CONNECTION"):
            parser.error("Use local Podman")
        if podman("info", "--format", "{{.Host.Security.Rootless}}") != "true":
            raise ValueError("Use rootless Podman")
        if auth and opts.add:
            manage_profiles(opts)
            opts.profiles = opts.add
        if opts.command == "build":
            subprocess.run(
                [
                    "podman",
                    "build",
                    "--target",
                    "runtime",
                    "--build-arg",
                    "IMAGE_DIR=.",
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
        workspace = Workspace(opts.project)
        if opts.command == "https":
            folder = workspace.state / workspace.current()
            if opts.set or opts.deny_all:
                rules = control.command(folder, "set", opts.set or [])
            elif opts.remove:
                rules = control.command(folder, "remove", opts.remove)
            else:
                rules = control.command(folder, "reset" if opts.reset else "list", [])
            print(
                "Public IPv4 hosts"
                if rules is None
                else "\n".join(sorted(rules)) or "Deny all"
            )
            return 0
        if opts.command == "gh-auth":
            if opts.add and not workspace.record.exists():
                command = ["t3-pod", "gh-auth", "--grant", *opts.add]
                if opts.project.resolve() != Path.cwd().resolve():
                    command[2:2] = ["--project", str(opts.project)]
                print("Granting needs a running session:", shlex.join(command))
                return 0
            manage(workspace.state, workspace.current(), opts)
            return 0
        if opts.command == "reset":
            workspace.reset()
            print(
                f"Removed {workspace.name} and its saved launch options. Kept: "
                "T3 threads, devcontainer caches and provider profiles."
            )
            return 0
        if opts.command == "window":
            return open_window(workspace)
        if opts.command == "stop":
            podman("stop", "-t", "5", workspace.current())
            return 0
        if opts.command in ("tcp", "verify"):
            cid = workspace.current()
            if (
                opts.command == "verify"
                and (workspace.state / cid / "devcontainer").exists()
            ):
                raise ValueError("verify checks the dedicated image only")
            command = "list"
            if opts.command == "tcp":
                if opts.grant is not None:
                    relay.key(opts.grant)
                    command = "grant " + opts.grant
                elif opts.revoke is not None:
                    relay.key(opts.revoke)
                    command = "revoke " + opts.revoke
            print(relay.request(workspace.state / cid, command), flush=True)
            if opts.command == "tcp":
                return 0
            rules = control.command(workspace.state / cid, "list", [])
            pypi = "allow" if destination("pypi.org:443", rules) else "deny"
            return subprocess.call(
                [
                    "podman",
                    "exec",
                    "--env",
                    f"T3_POD_PYPI={pypi}",
                    cid,
                    *engine.VERIFY,
                ]
            )
        argv = {
            "claude": ["claude", *rest],
            "codex": ["codex", *rest],
            "exec": rest,
        }.get(opts.command)
        if opts.command != "start" and workspace.running():
            changed = [
                key
                for key, value in vars(opts).items()
                if key not in ("command", "project", "yes") and value != defaults[key]
            ]
            if changed:
                parser.error("a session is running: launch options apply when starting")
            return attach(workspace, argv)
        prepared = prepare(workspace, opts, opts.yes)
        if prepared is None:
            return 1
        # A closed terminal or kill stops or removes the container as an exit.
        for number in (signal.SIGHUP, signal.SIGTERM):
            signal.signal(number, stop)
        return launch(workspace, prepared, opts.command == "start", argv)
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
