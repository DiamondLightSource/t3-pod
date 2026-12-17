# Launch a project's devcontainer

t3-pod can launch a project's own devcontainer instead of the dedicated
workspace image, so agents work in the same environment as VS Code, with
the same hardening. This version supports devcontainers made from the
[python-copier-template](https://github.com/DiamondLightSource/python-copier-template):
images based on `ghcr.io/diamondlightsource/ubuntu-devcontainer`, on x86-64.
By default the devcontainer runs as root, which is your own account, as
rootless devcontainers do in VS Code, and agents can `apt install`. The
container is kept for the next launch. `--strict` runs it as the image's
uid-1000 user with a read-only system instead (see [Profiles](#profiles)).

Install t3-pod as a package and provide the workspace image for its version
first (see [](installation.md)). The first use downloads the pinned
devcontainer CLI from npm, checks its SHA-256 digest and caches it
in `~/.cache/t3-pod`.

## Choose the devcontainer

In a project with `.devcontainer/devcontainer.json`, `t3-pod` and
`t3-pod shell` ask the following question.

```text
t3-pod: Use this project's devcontainer instead of the dedicated image? [Y/n]
```

Enter or `y` launches the devcontainer. `n` launches the dedicated image
exactly as before. To decide without the question:

- `--devcontainer` launches the devcontainer, and fails if the project has none.
- `--dedicated` launches the dedicated image.
- `--strict` uses the strict profile (see [Profiles](#profiles)) with either image.
- `-y`/`--yes` answers every prompt with yes, so it also picks the
  devcontainer. It never approves host-side code: the first launch of a
  devcontainer, and any launch after its input files change, must be
  approved interactively, so `-y` refuses them. Launch without `-y` to
  review and approve. Some configurations require review on every launch (see below).
- `--dedicated --strict -y` gives the earlier unattended behaviour: the
  dedicated image, read-only and removed at exit.

## What happens at launch

1. The devcontainer CLI reads the configuration. On first launch, when access
   changes, during host code review or with `--show-access`, t3-pod lists
   - the workspace mount. When it is the parent folder (as in ibek, whose
     `workspaceMount` is `..`), the parent is mounted **read-only** and only
     the project folder is writable below it, so the agent cannot change
     sibling projects. `--writable-parent` makes the whole parent writable,
     and the approval then names the risk;
   - the project's other mounts;
   - the renamed cache volumes;
   - the `runArgs` that were dropped;
   - the lifecycle hooks that will run in the pod.
2. t3-pod checks extra mounts against the workspace mount before approval.
3. **Approval.** `initializeCommand` and the image build (the Dockerfile, its
   build context and any features) run **on the host with network access**,
   as they do in VS Code. The first time, and whenever an input file changes,
   t3-pod lists them, with any Podman build options and the host
   environment variables (`${localEnv:...}`) the configuration copies, and
   asks `Approve this devcontainer's host commands and build? [y/N]`.
   `--yes` cannot answer this question.
   Approval covers `.devcontainer/`, the Dockerfile and the entire local
   build context, including ignored and untracked files. The context defaults
   to the Dockerfile's directory, so a project-root Dockerfile can mean
   reapproval even after `git add` changes `.git`. Symlinks in a local
   `.venv` can also force review every time. The prompt does not identify
   which files changed. Set `build.context` to a narrower directory relative
   to `devcontainer.json` where possible.
   Review is required **on every launch** for `initializeCommand` (except
   a simple `mkdir -p` with one literal absolute path), extra build options,
   inputs outside the project, symlinks or special files. In these cases
   `--yes` refuses to launch. Otherwise t3-pod saves approval in
   `~/.local/share/t3-pod/<key>/devcontainer-approval`. Changes to forwarded
   environment values such as `${localEnv:DISPLAY}` do not invalidate it.
4. On first launch or when access changes, review and approve the
   [workspace access settings](remember-launch-options.md).
5. `devcontainer up` runs. Its progress, the `initializeCommand` output, the
   Podman build and the lifecycle hooks stream to the terminal. On the first
   launch it creates the container and runs every hook. On later launches it
   starts the kept container again, so only `postStartCommand` runs (see
   [Profiles](#profiles)).
6. T3 starts with the environment the hooks saw: `remoteEnv`, the virtual
   environment's `PATH`, `VIRTUAL_ENV` and `UV_*`. The image's tools come first
   on `PATH`. `t3-pod` opens the T3 window, and `t3-pod shell` opens a shell
   in the devcontainer with the same environment, as do `t3-pod claude`,
   `t3-pod codex` and `t3-pod exec` (see [](terminal.md)). Exiting stops the container,
   or removes it with `--strict`. T3's output is written to
   `~/.local/share/t3-pod/<key>/t3.log`, and the previous session's to
   `t3.log.1`.

`window`, `stop`, `reset`, `https`, `tcp`, `gh-auth`, `glab-auth` and `verify` work
as they do with the dedicated image. See [](verify-workspace.md).

## What is honoured, replaced or dropped

These settings work as in VS Code, through the devcontainer CLI:

- `build` (Dockerfile, target and args), `image` and features;
- `initializeCommand`, and every lifecycle hook except `postAttachCommand`;
- `containerEnv` and `remoteEnv`;
- bind and named volume `mounts`, `workspaceMount` and `workspaceFolder`.

These are replaced:

- **`runArgs`** are merged with the [profile](#profiles)'s hardening, the
  same as the dedicated image's:
  - no network: HTTPS goes through the host broker via `HTTPS_PROXY`, and
    `NO_PROXY` keeps loopback, where T3 serves its MCP tools, direct (a
    project's own `NO_PROXY` or `no_proxy` is kept, with loopback added);
  - `no-new-privileges`, private IPC and PID namespaces;
  - by default, root with six capabilities and a writable system; with
    `--strict`, user `ubuntu` (uid 1000) with no capabilities, a read-only
    root filesystem and a tmpfs home (`/home/ubuntu`) that keeps the image's
    dotfiles.

  The project's own `runArgs` are handled by rule, in either the
  `--flag=value` or the `--flag value` form:

  | `runArgs` entry | Rule |
  | --- | --- |
  | `--security-opt=label=disable` | kept (t3-pod sets it too) |
  | `--security-opt=label=type:container_runtime_t` | kept, as `label=disable` |
  | `--net=host`, `--network=host` | dropped and listed in the summary: it would bypass the HTTPS broker |
  | `--device=/dev/net/tun` | dropped quietly: a claude-sandbox leftover |
  | `--security-opt=unmask=/proc/*` | dropped and listed: a claude-sandbox leftover |
  | `-e`/`--env NAME=value` | kept, like `containerEnv` |
  | `-v`/`--volume`, `--mount` | reviewed like `mounts` |
  | anything else | refused, naming the option |

  X11 and EPICS UDP discovery are unavailable. For Channel Access,
  use [TCP name servers](epics-ca-tcp).
- **User:** `containerUser` and `remoteUser` are `root` (`ubuntu` with
  `--strict`), and `updateRemoteUserUID` is off.
- **Shell setup:** python-copier-template images wire their prompt,
  completion, inputrc and history for root, so they work as they are by
  default. With `--strict`, before the first command t3-pod copies the
  image's `/root/terminal-config` into `/home/ubuntu/terminal-config` and adds
  the same two lines root's `.bashrc` and `.zshrc` have: run
  `ensure-user-terminal-config.sh`, then source `$USER_TERMINAL_CONFIG/bashrc`
  (or `zshrc`). Images without
  `/root/terminal-config/ensure-user-terminal-config.sh` are left unchanged.
- **Terminal config:** python-copier-template projects mount your whole
  `~/.config/terminal-config` at `/user-terminal-config`. t3-pod mounts the
  [provider profile](provider-profiles.md)'s folder there instead, as in the
  dedicated image. That is the same folder unless you use `--config-profile`:
  - the whole folder is read/write, even if the project asks for read-only,
    with the shell history
    (`.bash_eternal_history` and `.zsh_eternal_history`) that your VS Code
    devcontainers and other t3-pod projects use. **Agents can read and change
    everything in it** except the files below;
  - `bashrc`, `zshrc`, `inputrc` and `.env` are read-only if they exist.
    `--no-env-file` hides the `.env`;
  - `.codex`, `.claude` and `.claude.json` are also in the home (`/root`, or
    `/home/ubuntu` with `--strict`).

  As in VS Code, the image creates any of the three shell files you don't have
  in that folder, from its templates, when the first shell starts. A new file
  stays writable until the next launch, which mounts it read-only and so
  recreates the container.

  `--isolated` mounts none of this. Shells use the image's own settings, and
  their history stays in the container, or is lost at exit with `--strict`.

  Projects that don't mount terminal-config get only the provider files and
  `.env`. No other writable mount may contain the terminal-config folder.

  Earlier versions kept a separate history for each project. Those files are
  still in `t3-pod-history/<key>` in `~/.config/terminal-config`, and t3-pod no
  longer uses them.
- **Named volumes** are renamed to a t3-pod-only name per project,
  `t3-pod-<key>-cache-<name>`. The python-copier-template's
  `devcontainer-shared-cache` is shared with VS Code containers that run with
  host networking. A separate volume stops an agent poisoning the uv cache,
  pre-commit environments or virtual environments that those containers run
  later. The cost is a fresh download on the first launch.
- **T3 threads** live in the volume `t3-pod-<key>-devcontainer-threads`, kept
  separate from the dedicated image's volume.
- **Git identity:** only your global `user.name` and `user.email` are passed
  in, as `GIT_AUTHOR_*` and `GIT_COMMITTER_*`. Your Git configuration, with
  its credential helpers and aliases, is never mounted.

These are refused:

- Docker Compose devcontainers;
- `privileged`, `capAdd` and `securityOpt`;
- a mount of a host Podman or Docker socket, or of a folder containing one
  (such as `$XDG_RUNTIME_DIR`), and `DOCKER_HOST` or `CONTAINER_HOST`: they
  would give the agent full control of your account;
- a mount that overlaps Podman's storage or configuration, or is inside
  `docker`, `gcr`, `gnupg`, `keyring`, `systemd` or `t3-pod` in
  `$XDG_RUNTIME_DIR`, whose sockets control your host session or other t3-pod
  sessions. Other folders there, such as a read-only `bindfs` view, are allowed;
- `HOME`, `HTTPS_PROXY`, `https_proxy`, `IS_SANDBOX` or `T3_POD_*` in
  `containerEnv` or a `runArgs` `-e`, because t3-pod sets them;
- mount types other than bind and named volume;
- any mount, read-only or not, of a folder that is or contains your home,
  the terminal-config folder, the t3-pod state or `~/.config/t3-pod`, or
  `$XDG_RUNTIME_DIR`. A project directly in your home with a parent
  `workspaceMount` is therefore refused: move it into a folder of its own, or
  mount narrower folders with `--mount`. Bind mounts are non-recursive, so
  filesystems mounted below them are not visible;
- any writable mount that contains:
  - the t3-pod installation (its package, Python environment or interpreter);
  - `~/.config/t3-pod`;
  - the terminal-config folder;
  - the t3-pod state directory.

With `--writable-parent` this means t3-pod must not be checked out or
installed next to the project. Install it with `uv tool install`.

## Inside the devcontainer

- The tools come from the workspace image, mounted read-only at `/t3pod`.
- The `gh`, `glab` and `gh-auth` clients and in-container `verify-sandbox` need
  `/usr/bin/python3`. Verification also needs `/usr/bin/curl` in the project image.
- [TCP grants](tcp-relay.md) work as in the dedicated image, with the
  project image's own `ssh`, `telnet` or IOC.

## Profiles

Both the dedicated image and devcontainers use one of two profiles.

| | Default | `--strict` |
| --- | --- | --- |
| User | root, which is your account | uid 1000, mapped to your account |
| Capabilities | `CHOWN DAC_OVERRIDE FOWNER SETUID SETGID SETFCAP` | none |
| Root filesystem | writable | read-only |
| `apt install` | yes | no |
| Container at exit | stopped and kept | removed |

`SETFCAP` lets Codex's command sandbox (bubblewrap) work as root on RHEL 8.
The other five are what `apt-get install` needs. `IS_SANDBOX=1` is set so
Claude Code allows full-access threads as root.

**Kept container.** The next launch in the same project folder starts the
same container again, after the same inspection as a new one, so installed
packages, the virtual environment and other changes to the system are
still there and only `postStartCommand` runs. t3-pod recreates it, and says
why, when any of these change:

- the t3-pod version or workspace image;
- files under `.devcontainer/` or the Dockerfile;
- the profile, the image choice (dedicated or devcontainer), or the mounts:
  `--mount`, `--mount-rw`, `--isolated`, `--config-profile`, `--env-file`,
  `--no-env-file` and `--writable-parent`;
- your Git `user.name` or `user.email`.

Changes only to build context files can require fresh approval without
rebuilding the kept container. Use `t3-pod reset` to force a rebuild.

`t3-pod reset` removes the kept container. The T3 threads volume, the cache
volumes and provider profiles stay. A `--strict` launch also removes a kept
container, with a warning before you approve the launch, and its own
container is removed at exit. A desktop launch survives closing the
launching terminal. A foreground launch ends when its owner terminal
closes. See [](terminal.md) for session lifetime and attachments.

**Switching profiles.** A devcontainer's virtual environments, such as
`.tox`, built in one profile point at interpreters in that profile's home
(`/root` or `/home/ubuntu`). After switching between the default and
`--strict`, remove them, for example `rm -rf .tox`, and let the tools
rebuild them.

**apt.** At each start t3-pod points apt at the HTTPS broker: it changes
`http://` to `https://` for `archive.ubuntu.com`, `security.ubuntu.com` and
`ppa.launchpadcontent.net` in `/etc/apt/sources.list` and
`/etc/apt/sources.list.d/`, and sets `Acquire::https::Proxy`. Then, as root
in a T3 terminal or `t3-pod shell`:

```bash
apt-get update
apt-get install -y graphviz
```

Packages stay until the container is recreated or reset.

apt works only with HTTPS repositories. t3-pod rewrites the Ubuntu archive,
security and Launchpad PPA sources to HTTPS for you. Any other repository
must already use `https://`: one that serves only plain HTTP gets
`403 Forbidden` from the broker. If you launch with `--allow`, include
`archive.ubuntu.com`, `security.ubuntu.com` and, for PPAs,
`ppa.launchpadcontent.net`.

See [](../explanations/security-model.md) for what each profile gives up.
