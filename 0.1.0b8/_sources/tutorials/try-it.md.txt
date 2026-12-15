# Try a disposable workspace

This tutorial launches T3 Code on a throwaway project, checks the sandbox
and shuts it down again.

**Experimental.** Start with a disposable, trusted project. Treat the
mounted folder, Git metadata, terminals, T3 state and shared provider
files as accessible to the agent. By default this includes credentials,
history, settings and any `.env` in `~/.config/terminal-config`. Use
`--isolated --no-gh-auth` for a first test without those integrations.
Do not use this to isolate untrusted code on a sensitive workstation.

## Requirements

Use Linux on x86-64 or ARM64, [uv](https://docs.astral.sh/uv/), local rootless Podman,
iproute2 and Chrome or Chromium. uv supplies Python 3.11 or newer if the
system Python is older. Tested on x86-64 Ubuntu 26.04 with Podman 5.7.
Keep the launcher installation or checkout outside the project you give
the agent.

## Install and launch

Install the released launcher from PyPI and launch it on a throwaway
project. The first launch pulls the published workspace image for the
installed version (x86-64 only), as described in [](installation.md).

```bash
uv tool install t3-pod
project=$(mktemp -d)
git init "$project"
t3-pod --project "$project" --isolated --no-gh-auth
```

For a development version, or on ARM64, install from a trusted checkout
and build the image locally instead. The build downloads pinned T3, Codex
and Claude Code archives and checks their SHA-256 hashes.

```bash
git clone https://github.com/DiamondLightSource/t3-pod.git
cd t3-pod
uv tool install .
t3-pod build
```

The launcher asks before mounting the project.
The first window uses T3's one-time pairing URL. Its fragment can appear
in the browser process arguments. Once the window opens, you get your
host prompt back. You can close this terminal or run commands here.

```bash
t3-pod verify --project "$project"
t3-pod shell --project "$project"
```

Close the window while that shell stays open. From another host terminal
you can reopen it with `t3-pod window --project "$project"`. With the window
closed, exit the last attached shell to stop the session. T3's integrated
terminals do not keep it running. To force a stop, use
`t3-pod stop --project "$project"`.

Save your work before closing. Relaunching restores persistent files and
threads, but cannot recover running processes or unsaved work. The default
container keeps installed packages until recreation or `t3-pod reset`.
A `--strict` container is removed at exit.

The project defaults to the current directory. Use `shell` to skip the
window, or to open more shells in a running session; see
[](../how-to/terminal.md) for Claude Code, Codex and other commands. Set
`T3_POD_BROWSER` to select a Chromium-based browser. The window also
works over `ssh -X`: a TCP display such as `localhost:10.0` is relayed
into the browser's network namespace. After pulling a new version of a
checkout, repeat `uv tool install --force .` and `t3-pod build`.
Without installing, `./t3-pod` in the checkout runs the same launcher
with the system `python3`, which must be 3.11 or newer. See
[](installation.md) for version matching and upgrades.

External web links in replies open in your default desktop browser via
`xdg-open`, with your usual logins. Check the destination before clicking.
If the opener is unavailable or a menu action appears to do nothing,
right-click the link and copy its address into your browser. In Linked
Items, right-click a link for **Open in desktop browser** or use the
ellipsis for T3's own actions. Other menu commands and buttons such as
**Manage usage** may still open a confined window or do nothing.
Terminal links to loopback addresses such as `localhost` and `127.0.0.1`
can be silently refused. The desktop browser and the workspace
have separate loopback interfaces.

## Next steps

- [](../explanations/security-model.md) describes what the agent can reach.
- [](../how-to/provider-profiles.md) shares Claude and Codex logins across projects.
- [](../how-to/github-access.md) grants GitHub tokens from the host keyring.
- [](../how-to/https-policy.md) narrows outbound HTTPS to named hosts.
- [](../how-to/verify-workspace.md) checks a running session.
