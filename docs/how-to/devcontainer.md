# Launch a project's devcontainer

t3-pod can launch a project's own devcontainer instead of the dedicated
workspace image, so agents work in the same environment as VS Code, with
the same hardening. This version supports devcontainers made from the
[python-copier-template](https://github.com/DiamondLightSource/python-copier-template):
images based on `ghcr.io/diamondlightsource/ubuntu-devcontainer` with a
uid-1000 `ubuntu` user, on x86-64.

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
- `-y`/`--yes` answers every prompt with yes, so it also picks the devcontainer
  and approves its host-side code. Once you have approved a configuration,
  `-y` refuses to launch if any of its input files have changed. Launch
  without `-y` to review the change.
- `--dedicated -y` gives the earlier unattended behaviour.
- `--live-tools` always uses the dedicated image and cannot be combined with
  `--devcontainer`.

## What happens at launch

1. The devcontainer CLI reads the configuration and t3-pod prints a summary:
   - the writable workspace mount, with a note when it is the parent folder
     (as in ibek, whose `workspaceMount` is `..`);
   - the project's other mounts;
   - the renamed cache volumes;
   - the dropped `runArgs`;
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

- **`runArgs`** are replaced by the dedicated image's hardening:
  - no network: HTTPS goes through the host broker via `HTTPS_PROXY`;
  - all capabilities dropped, with `no-new-privileges` and private IPC;
  - a read-only root filesystem with a tmpfs home;
  - user `ubuntu` as uid and gid 1000, mapped to your account.

  The summary lists the project's own `runArgs` as dropped. So `--net=host`
  (X11 `DISPLAY`, EPICS Channel Access) and `--device` options do not work.
- **User:** `containerUser` and `remoteUser` are `ubuntu`, and
  `updateRemoteUserUID` is off.
- **Terminal config:** a mount of your default terminal-config folder
  (`~/.config/terminal-config`, mounted at `/user-terminal-config` by
  python-copier-template projects) is replaced by t3-pod's provider profile
  mounts, as in the dedicated image:
  - `.codex`, `.claude` and `.claude.json` are bound into `/home/ubuntu` and
    `/user-terminal-config`;
  - the profile's `.env` is mounted read-only.

  `--isolated` mounts none of them, and `--config-profile` uses the named
  profile. The summary says when the replacement happens. No other writable
  mount may contain the terminal-config folder.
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
- mount types other than bind and named volume;
- any writable mount that contains:
  - the t3-pod installation (its package, Python environment or interpreter);
  - `~/.config/t3-pod`;
  - the terminal-config folder;
  - the t3-pod state directory.

With a parent `workspaceMount` this means t3-pod must not be checked out or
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

See [](../explanations/security-model.md) for the risks and known
limitations of this mode.
