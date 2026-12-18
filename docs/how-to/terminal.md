# Work from the terminal

Run Claude Code, Codex, a shell or any command in a project's pod from a
host terminal. Every command runs in `/workspaces/<name>`, as the profile's
user (root by default, uid 1000 with `--strict`), with the devcontainer's
environment when the project uses one. Arguments pass through unchanged.

```bash
t3-pod claude              # Claude Code, e.g. t3-pod claude --resume
t3-pod codex               # Codex, e.g. t3-pod codex resume
t3-pod shell               # bash or zsh, tagged [t3-pod <name>]
t3-pod exec -- tox -p      # any command
```

Claude Code starts in its normal permission mode and Codex in its normal
sandboxed mode. The default profile sets `IS_SANDBOX=1`, so
`t3-pod claude --dangerously-skip-permissions` works if you pass it.

`t3-pod shell` shows a `[t3-pod <name>]` tag before the prompt. Its
settings depend on the mode:

- **Devcontainer:** bash, with your `bashrc` and shared history if the project
  mounts terminal-config, as in VS Code, unless you use `--isolated` (see
  [](devcontainer.md)).
- **Dedicated image:** zsh if your terminal-config folder has a `zshrc`,
  otherwise bash, with your settings and shared history (see
  [below](shell-settings)).
- **Dedicated image with `--isolated`:** plain bash with the image's settings
  and no shared history.

T3 threads and `t3-pod claude` share the same Claude Code history, but the
`t3-pod claude --resume` picker lists only terminal sessions: T3 runs Claude
Code through the Agent SDK, and the picker leaves those sessions out. Resume
one by its session ID instead, `t3-pod claude --resume <session-id>`. The IDs
are the file names in `~/.claude/projects/-workspaces-<name>/` in the pod.

(shell-settings)=
## Shell settings in the dedicated image

`t3-pod shell` and T3's terminals use the same files in
`~/.config/terminal-config` as python-copier-template devcontainers do in
VS Code and t3-pod:

- `bashrc`, `zshrc` and `inputrc` hold your settings. T3 and its agents also
  get `SHELL=/usr/bin/zsh` if you have a `zshrc`, and `SHELL=/bin/bash` if not.
- `.bash_eternal_history` and `.zsh_eternal_history` hold your history,
  shared with those devcontainers and every project on the same profile.

The image has the template's default settings and Oh My Zsh with all its
themes but only the `git` plugin. Set a theme in your `zshrc`, above the line
that loads the defaults:

```bash
ZSH_THEME=dst
source ~/terminal-config/zshrc-default
```

A few themes rebuild the prompt before every command and hide the
`[t3-pod <name>]` tag.

If one of the three files is missing, its settings are skipped and t3-pod
doesn't create it. Without a `bashrc`, bash keeps its history in the
container only. Restart t3-pod after adding or editing one of these files
on the host. With `--config-profile`, the files come from that profile's
folder. Agents can read and change the rest of the folder, including your
history. See [](provider-profiles.md).

(python-projects)=
## Python projects in the dedicated image

The dedicated image has [uv](https://docs.astral.sh/uv/) and `uvx`, so a
Python project works without a devcontainer. From the project root of one
that provides tox and a `docs-autobuild` environment, as
python-copier-template projects do:

```bash
uv sync
uv run tox -e docs-autobuild
```

The project folder is shared with the host, so the pod keeps its own
environments beside the host's: uv uses `.venv-pod` at the project root and
tox uses `.tox-pod` in the folder it runs from. Your host `.venv` and `.tox`
are left alone. Both tools put a `.gitignore` in these folders, so Git skips
them. Host editors can see `.venv-pod` too: keep the host interpreter selected
there.

Run tox through `uv run`. python-copier-template projects use tox-uv-bare,
which runs commands from the active environment, so plain `tox -e docs`
cannot find `sphinx-build`.

Downloads need HTTPS access, which `--agents-only` blocks. A restricted
policy needs `pypi.org` and `files.pythonhosted.org`, plus `github.com` and
`release-assets.githubusercontent.com` if uv downloads a Python (see
[](https-policy.md)). uv keeps its cache and any Python it downloads in
`/root`. With `--strict` that is a temporary folder, so they are lost at exit
and the next `uv sync` downloads them again.

sphinx-autobuild serves on the pod's `127.0.0.1:8000`. Run
`t3-pod forward 8000:18000` on the host and open `http://127.0.0.1:18000`
(see [](tcp-relay.md)).

Devcontainers keep their own uv and settings; this section doesn't apply.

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
`--project PATH` or `--pod NAME`:

```text
Pod           demo (dedicated, launched from ~/code/demo)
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

(pod-names)=

## Tell pods apart

Each pod has a name: its folder's name, made safe for prompts and commands
and given a `-2`, `-3` suffix if another pod already has it. Choose one at
launch with `--name NAME`. A name never changes on its own, and it shows in
`t3-pod status`, the access summary, the hints the in-pod `gh-auth` prints
and the `[t3-pod NAME]` prompt tag of `t3-pod shell`. T3's own terminals show
the tag too in the dedicated image, but not in a devcontainer, whose prompt
comes from the project's image. `t3-pod list` shows them all:

```text
NAME          STATE    MODE          LAUNCH FOLDER        MOUNTED ROOT       GITHUB
builder2ibek  running  devcontainer  ~/work/builder2ibek  ~/work (writable)  readonly, edit
work          stopped  dedicated     ~/work               ~/work             -
```

Every command that takes `--project PATH` also takes `--pod NAME`, as in
`t3-pod gh-auth --pod builder2ibek --grant edit`. Without either, the current
folder picks the pod. A devcontainer launched with `--writable-parent`, or one
that mounts its parent read-only, also mounts the folders beside it, so two
pods can share a folder. Then a command run there names the other running
pod on stderr:

```text
Applying to pod work (dedicated). Pod builder2ibek (devcontainer) also mounts this folder; use --pod builder2ibek for it.
```

Pods launched before names existed get one the next time a command uses
them, and show in `t3-pod list` from then on.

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

T3 also has its own [preview browser](preview-browser.md).
