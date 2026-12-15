# Launch a project's devcontainer

t3-pod can launch a project's own devcontainer instead of the dedicated
workspace image, so agents work in the same environment as VS Code, with
the same hardening. This version supports devcontainers made from the
[python-copier-template](https://github.com/DiamondLightSource/python-copier-template):
images based on `ghcr.io/diamondlightsource/ubuntu-devcontainer`, on x86-64.
The devcontainer runs as the image's uid-1000 user (`ubuntu`), mapped to your
own account, as the dedicated image does. An experimental root mode is
described [below](#experimental-root-mode).

Install t3-pod as a package and provide the workspace image for its version
first (see [](../tutorials/installation.md)).

## Choose the devcontainer

In a project with `.devcontainer/devcontainer.json`, `t3-pod` and
`t3-pod shell` print two blank lines and ask:

```text
This project has a devcontainer. Launch it with t3-pod hardening instead of the dedicated image? [Y/n]
```

Enter or `y` launches the devcontainer. `n` launches the dedicated image
exactly as before. To decide without the question:

- `--devcontainer` launches the devcontainer, and fails if the project has none.
- `--dedicated` launches the dedicated image.
- `--devcontainer-root` launches the devcontainer as root
  ([experimental](#experimental-root-mode)).
- `-y`/`--yes` answers every prompt with yes, so it also picks the devcontainer
  and approves its host-side code. Once you have approved a configuration,
  `-y` refuses to launch if any of its input files have changed. Launch
  without `-y` to review the change.
- `--dedicated -y` gives the earlier unattended behaviour.
- `--live-tools` always uses the dedicated image and cannot be combined with
  `--devcontainer`.

## What happens at launch

1. The devcontainer CLI reads the configuration and t3-pod prints a summary:
   - the workspace mount. When it is the parent folder (as in ibek, whose
     `workspaceMount` is `..`), the parent is mounted **read-only** and only
     the project folder is writable below it, so the agent cannot change
     sibling projects. `--writable-parent` makes the whole parent writable,
     and the approval then names the risk;
   - the project's other mounts;
   - the renamed cache volumes;
   - the `runArgs` that were dropped;
   - the lifecycle hooks that will run in the pod.
2. The usual HTTPS, provider profile and extra mount lines follow. Extra
   mounts are checked against the workspace mount at this point.
3. **Approval.** `initializeCommand` and the image build (the Dockerfile, its
   build context and any features) run **on the host with network access**,
   as they do in VS Code. The first time, and whenever an input file changes,
   t3-pod lists them and asks
   `Approve this devcontainer's host commands and build? [y/N]`.
   The input files are `devcontainer.json`, every other file under
   `.devcontainer/` (including `devcontainer-lock.json`) and the Dockerfile.
   Values resolved from your environment, such as `${localEnv:DISPLAY}`, do
   not trigger a new approval. The approval record is kept in
   `~/.local/share/t3-pod/<key>/devcontainer-approval`.
4. The usual `Start with agent write access? [y/N]` prompt.
5. `devcontainer up` runs. Its progress, the `initializeCommand` output, the
   Podman build and the lifecycle hooks stream to the terminal. Each launch
   creates a fresh container, so `onCreateCommand` and `postCreateCommand` run
   every time. The cache volumes keep this quick.
6. T3 starts with the environment the hooks saw: `remoteEnv`, the virtual
   environment's `PATH`, `VIRTUAL_ENV` and `UV_*`. The image's tools come first
   on `PATH`. `t3-pod` opens the T3 window, and `t3-pod shell` opens a shell
   in the devcontainer with the same environment. Exiting stops and removes the
   container. T3's output is written to `~/.local/share/t3-pod/<key>/t3.log`.

`window`, `stop`, `https`, `tcp` and `gh-auth` work as they do with the
dedicated image. `t3-pod verify` and `t3-pod install` support only the
dedicated image.

## What is honoured, replaced or dropped

These settings work as in VS Code, through the devcontainer CLI:

- `build` (Dockerfile, target and args), `image` and features;
- `initializeCommand`, and every lifecycle hook except `postAttachCommand`;
- `containerEnv` and `remoteEnv`;
- bind and named volume `mounts`, `workspaceMount` and `workspaceFolder`.

These are replaced:

- **`runArgs`** are merged with the dedicated image's hardening:
  - no network: HTTPS goes through the host broker via `HTTPS_PROXY`;
  - all capabilities dropped, with `no-new-privileges` and private IPC;
  - a read-only root filesystem with a tmpfs home (`/home/ubuntu`) that keeps
    the image's dotfiles;
  - user `ubuntu` as uid and gid 1000, mapped to your account.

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

  Without host networking, X11 `DISPLAY` and EPICS Channel Access do not work
  yet. They are tracked in
  [t3-pod#33](https://github.com/DiamondLightSource/t3-pod/issues/33).
- **User:** `containerUser` and `remoteUser` are `ubuntu`, and
  `updateRemoteUserUID` is off.
- **Shell setup:** python-copier-template images wire their prompt,
  completion, inputrc and history for root only. Before the first command,
  t3-pod copies the image's `/root/terminal-config` into
  `/home/ubuntu/terminal-config` and adds the same two lines root's `.bashrc`
  and `.zshrc` have: run `ensure-user-terminal-config.sh`, then source
  `$USER_TERMINAL_CONFIG/bashrc` (or `zshrc`). T3 terminals and the launch
  shell both load it. Images without
  `/root/terminal-config/ensure-user-terminal-config.sh` are left unchanged.
- **Terminal config:** python-copier-template projects mount your whole
  `~/.config/terminal-config` at `/user-terminal-config`. t3-pod replaces that
  mount with:
  - its `bashrc`, `zshrc` and `inputrc`, read-only, so your prompt and
    settings load;
  - a per-project shell history (`.bash_eternal_history` and
    `.zsh_eternal_history`, kept in `t3-pod-history/<key>` in your
    terminal-config folder) instead of the shared one;
  - t3-pod's provider profile mounts, as in the dedicated image: `.codex`,
    `.claude` and `.claude.json` in the home, and the profile's `.env`
    read-only at `/user-terminal-config/.env`.

  Nothing else from that folder is visible. `--isolated` mounts no provider
  files, and `--config-profile` uses the named profile. The summary says when
  the replacement happens. No other writable mount may contain the
  terminal-config folder.
- **Named volumes** are renamed to a t3-pod-only name per project,
  `t3-pod-<key>-cache-<name>`. The python-copier-template's
  `devcontainer-shared-cache` is shared with VS Code containers that run with
  host networking. A separate volume stops an agent poisoning the uv cache,
  pre-commit environments or virtual environments that those containers run
  later. The cost is a fresh download on the first launch.
- **T3 threads** live in the volume `t3-pod-<key>-devcontainer-threads`, kept
  separate from the dedicated image's volume because the workspace paths differ.

These are refused:

- Docker Compose devcontainers;
- `privileged`, `capAdd` and `securityOpt`;
- a mount of a host Podman or Docker socket, or of a folder containing one
  (such as `$XDG_RUNTIME_DIR`), and `DOCKER_HOST` or `CONTAINER_HOST`: they
  would give the agent full control of your account;
- `HOME`, `HTTPS_PROXY`, `https_proxy`, `IS_SANDBOX` or `T3_POD_*` in
  `containerEnv` or a `runArgs` `-e`, because t3-pod sets them;
- mount types other than bind and named volume;
- any writable mount that contains:
  - the t3-pod installation (its package, Python environment or interpreter);
  - `~/.config/t3-pod`;
  - the terminal-config folder;
  - the t3-pod state directory.

With `--writable-parent` this means t3-pod must not be checked out or
installed next to the project. Install it with `uv tool install`.

## Inside the devcontainer

- The tools come from the workspace image, mounted read-only at `/t3pod`.
- The `gh` and `gh-auth` broker clients need `/usr/bin/python3` in the
  devcontainer image. python-copier-template images have it.
- The project image has no `socat` for [TCP grants](tcp-relay.md). Run the
  workspace image's copy through its own loader instead:

  ```bash
  /t3pod/lib64/ld-linux-x86-64.so.2 --library-path /t3pod/usr/lib/x86_64-linux-gnu \
      /t3pod/usr/bin/socat TCP-LISTEN:9500,bind=127.0.0.1,reuseaddr,fork \
      UNIX-CONNECT:/egress/tcp-192.0.2.1-5000
  ```

## Experimental root mode

`--devcontainer-root` launches the devcontainer as root in the default
rootless mapping, where root is your own account, as rootless devcontainers
run in VS Code. The image's shell setup in `/root` works without the bridge,
and `IS_SANDBOX=1` is set so Claude Code allows full-access threads as root.
Everything else is the same.

It is experimental because Codex's command sandbox fails there: every
sandboxed Codex command stops with
`bwrap: setting up uid map: Operation not permitted`. Codex's sandbox is
what lets Claude Auto threads work with Codex threads in T3, so use the
default mode for that.

See [](../explanations/security-model.md) for the risks and known
limitations of this mode.
