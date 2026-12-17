# Work from the terminal

Run Claude Code, Codex, a shell or any command in a project's pod from a
host terminal. Every command runs in `/workspaces/<name>`, as the profile's
user (root by default, uid 1000 with `--strict`), with the devcontainer's
environment when the project uses one. Arguments pass through unchanged.

```bash
t3-pod claude              # Claude Code, e.g. t3-pod claude --resume
t3-pod codex               # Codex, e.g. t3-pod codex resume
t3-pod shell               # bash, tagged [t3-pod <name>]
t3-pod exec -- tox -p      # any command
```

Claude Code starts in its normal permission mode and Codex in its normal
sandboxed mode. The default profile sets `IS_SANDBOX=1`, so
`t3-pod claude --dangerously-skip-permissions` works if you pass it.

`t3-pod shell` shows a `[t3-pod <name>]` tag before the prompt. Its
settings depend on the mode:

- **Devcontainer:** your `bashrc` and per-project shell history from
  terminal-config, as the devcontainer's own terminals have them (see
  [](devcontainer.md)).
- **Dedicated image:** the image's root `.bashrc`, which the agent can
  change, and no shared history.
- **`--strict` dedicated image:** only the image's `/etc/bash.bashrc`.

T3 threads and `t3-pod claude` share the same Claude Code history, but the
`t3-pod claude --resume` picker lists only terminal sessions: T3 runs Claude
Code through the Agent SDK, and the picker leaves those sessions out. Resume
one by its session ID instead, `t3-pod claude --resume <session-id>`. The IDs
are the file names in `~/.claude/projects/-workspaces-<name>/` in the pod.

## Sessions

Plain `t3-pod` starts a desktop session and returns your host prompt once
the window is running. You can close the launching terminal. From the same
project, `shell`, `claude`, `codex` and `exec` attach without another launch
prompt. Each runs in the foreground. If the window closes unexpectedly,
check `~/.local/share/t3-pod/<key>/desktop.log` for launcher errors. The
next successful desktop launch replaces this log.

A desktop session stops when the window and the last attached host command
have both exited. While a command remains attached, `t3-pod window` reopens
the GUI. Integrated terminals do not count. Save before closing the window.
Relaunching restores persistent state, but running processes and unsaved
work are lost. `t3-pod stop` ends the session even with attachments.

If no session is running, the command starts one with the usual
approval prompts, then runs in the foreground. T3 starts too, without a
window: `t3-pod window` opens it. The session uses the project's saved
launch options, as plain `t3-pod` does. Launch options such as `--strict`
or `--allow` go before the command, for example
`t3-pod --strict claude --model opus`. They apply only when starting a
session; t3-pod refuses them while one is running.

The terminal that starts a foreground session owns it. When its command
exits, t3-pod stops the container or removes it under `--strict`. If other
terminals are attached, t3-pod first asks before cutting them off.

```text
t3-pod: Stop now and disconnect 1 attached terminal? [y/N]
```

Answer `n` to keep the session up until they exit; Ctrl-C then stops it at
once. A closed owner terminal stops the session without asking.

(project-status)=

## See what a project can reach

Run `t3-pod status` on the host, in the project folder or with
`--project PATH`:

```text
Project       ~/code/demo
Session       Running. This is the access in force now.
Image         Dedicated t3-pod image
Profile       Default (root with six capabilities, writable system)
HTTPS         Fully open: any public host on port 443
TCP           plc-01:22,23 (192.0.2.10)
Port forwards Pod 127.0.0.1:8000 -> host 127.0.0.1:18000 (all host users)
Read/write    ~/code/demo -> /workspaces/demo
Read-only     ~/data -> /mnt/data
t3-pod's own  /egress, /t3pod (read-only); /root/.t3 (read/write)
GitHub        none
GitLab        none
```

For a running session this comes from the live brokers and the container's
real mounts, so it includes grants changed since launch. Otherwise it shows
what the next plain `t3-pod` would use, from saved options and host defaults,
and marks what only a launch can settle. It starts and changes nothing.

## Open desktop links

Set `T3_POD_BROWSER` on the host to select a Chromium-based browser for
the T3 window. Its first pairing URL can appear in browser process
arguments. Keep it private.

Web links in replies and supported PR, sign-in and terminal controls
open via `xdg-open` in your usual desktop browser, outside the workspace
network policy. Check the destination before using your desktop logins.
If a link fails, copy its address or right-click a Linked Item and choose
**Open in desktop browser**. To open a workspace server on the host,
[forward its port](tcp-relay.md).

T3's own preview browser works in the prebuilt image. Public pages must use
HTTPS. T3's separate HTML render check may not load scripts from public sites.
