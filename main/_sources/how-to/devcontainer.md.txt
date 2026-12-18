# Launch a project's devcontainer

t3-pod can run a project's own devcontainer instead of the dedicated image, so
agents get the same tools as you do in VS Code. The container has the same
[network limits and hardening](../explanations/security-model.md) as the
dedicated image.

It supports devcontainers made from the
[python-copier-template](https://github.com/DiamondLightSource/python-copier-template),
with images based on `ghcr.io/diamondlightsource/ubuntu-devcontainer`, on
x86-64. T3's [preview browser](preview-browser.md) doesn't work in them yet.

## Launch it

In a project with `.devcontainer/devcontainer.json`, run `t3-pod` or
`t3-pod shell`:

1. Press Enter at the first question, or type `n` for the dedicated image:

   ```text
   t3-pod: Use this project's devcontainer instead of the dedicated image? [Y/n]
   ```

2. Review the commands and build files that run **on the host with network
   access**, as they do in VS Code. Type `y` only if you trust them:

   ```text
   Approve this devcontainer's host commands and build? [y/N]
   ```

3. Review the workspace's mounts and network access, then type `y`.

The first launch downloads the devcontainer CLI, builds the image and runs the
project's setup, so it takes longer. t3-pod remembers your choice. To switch,
launch with `--dedicated` or `--devcontainer`.

If the project mounts its parent folder, as ibek does, agents can read sibling
projects but write only to this one. `--writable-parent` lets them write to
them all, so t3-pod must not be installed or checked out there.

If T3 doesn't start, see its log in `~/.local/share/t3-pod/<key>/t3.log`.

## When t3-pod asks for approval again

Approval covers `initializeCommand`, `.devcontainer/`, the Dockerfile and
everything in the build context, including ignored and untracked files. Any
change there needs approval again, and the prompt doesn't say which file
changed.

By default the build context is the Dockerfile's folder. If that is the project
root, even `git add` can trigger it. Set `build.context` to a narrower folder
to avoid this.

t3-pod asks on **every** launch if the project has any of these:

- an `initializeCommand` other than `mkdir -p` with one absolute path
- extra build options
- build inputs outside the project, symlinks (such as those in a `.venv`) or
  special files

`--yes` never approves host code. It refuses to launch instead.

## Profiles

Both the dedicated image and devcontainers use one of two profiles.

| | Default | `--strict` |
| --- | --- | --- |
| User | root, which is your account | uid 1000, mapped to your account |
| Capabilities | `CHOWN DAC_OVERRIDE FOWNER SETUID SETGID SETFCAP` | none |
| Root filesystem | writable | read-only |
| `apt install` | yes | no |
| Container at exit | stopped and kept | removed |

In the default profile, root in the container is your own account, as in VS
Code.

### The kept container

The next launch reuses the container, so installed packages and virtual
environments are still there and only `postStartCommand` runs. t3-pod recreates
it, and says why, when any of these change:

- the t3-pod version or workspace image
- files under `.devcontainer/` or the Dockerfile
- the profile, the choice of image or the mounts, including provider and
  environment file options
- your Git `user.name` or `user.email`

Changing a build context file outside `.devcontainer/` can ask for approval
again without rebuilding the container. `t3-pod reset` forces a rebuild. T3
threads, cache volumes and provider profiles stay. Switching to `--strict` also
removes the kept container.

If a later launch fails, t3-pod still keeps the container, unless it fails the
safety checks. If it keeps failing to start, run `t3-pod reset`. A new container
whose first launch fails is removed.

After switching profiles, delete virtual environments such as `.tox` and let
the tools rebuild them. They point at a Python in the other profile's home.

### Install packages with apt

In the default profile, run this in a T3 terminal or `t3-pod shell`:

```bash
apt-get update
apt-get install -y graphviz
```

Packages stay until the container is recreated. t3-pod switches the Ubuntu and
Launchpad PPA sources to HTTPS. Any other repository must already use
`https://`, or it gets `403 Forbidden`.

If you launch with `--allow`, include `archive.ubuntu.com`,
`security.ubuntu.com` and, for PPAs, `ppa.launchpadcontent.net`.

## What t3-pod does with your configuration

### What works as in VS Code

- `build`, `image` and features
- `initializeCommand` and every lifecycle hook except `postAttachCommand`
- `containerEnv` and `remoteEnv`
- bind and named volume `mounts`, `workspaceMount` and `workspaceFolder`

### What is replaced

- **`runArgs`** are kept, dropped or refused by rule:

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

  HTTPS goes through the host's proxy. X11 and EPICS UDP discovery are
  unavailable. For Channel Access, use [TCP name servers](epics-ca-tcp).
- **User:** always `root`, or `ubuntu` with `--strict`.
- **Terminal config:** python-copier-template projects mount your whole
  `~/.config/terminal-config` at `/user-terminal-config`. t3-pod mounts your
  [provider profile](provider-profiles.md)'s folder there instead, as in the
  dedicated image. It is the same folder unless you use `--config-profile`.
  - The folder is read/write, even if the project asks for read-only, and
    includes the shell history your VS Code devcontainers use. **Agents can
    read and change everything in it** except `bashrc`, `zshrc`, `inputrc` and
    `.env`, which are read-only if they exist at launch.
  - As in VS Code, the image creates any missing shell file there when the
    first shell starts. The next launch makes it read-only and recreates the
    container.
  - Starting bash inside another shell can cut the shared history to 2,000
    lines. This happens in VS Code too, but not in the dedicated image.
  - `--isolated` mounts none of this. History then stays in the container, or
    is lost at exit with `--strict`.

  Projects that don't mount terminal-config get only the provider files and
  `.env`. No other writable mount may contain the terminal-config folder.
- **Named volumes** are renamed for each project, so an agent can't tamper with
  caches that your VS Code containers use. The first launch downloads their
  contents again.
- **T3 threads** are separate from the dedicated image's threads.
- **Git identity:** only your global `user.name` and `user.email` are passed in.

(devcontainer-refused)=
### What is refused

- Docker Compose devcontainers
- `privileged`, `capAdd` and `securityOpt`
- `HOME`, `HTTPS_PROXY`, `https_proxy`, `IS_SANDBOX` or `T3_POD_*` in
  `containerEnv` or `runArgs`, because t3-pod sets them
- `DOCKER_HOST` or `CONTAINER_HOST`
- mount types other than bind and named volume
- mounts, even read-only, of:
  - a host Podman or Docker socket, or a folder containing one
  - a folder that is or contains your home, the terminal-config folder, t3-pod's
    state, `~/.config/t3-pod` or `$XDG_RUNTIME_DIR`, apart from the
    terminal-config mount that t3-pod replaces
  - Podman's storage or configuration
  - `docker`, `gcr`, `gnupg`, `keyring`, `systemd` or `t3-pod` in
    `$XDG_RUNTIME_DIR`, whose sockets control your host session or other t3-pod
    sessions. Other folders there, such as a read-only `bindfs` view, are allowed
- writable mounts that contain the t3-pod installation

A project directly in your home that mounts its parent is therefore refused.
Move it into a folder of its own. Bind mounts don't include filesystems mounted
below them.

## What the project image needs

t3-pod's own tools are mounted read-only at `/t3pod`. `gh`, `glab`, `gh-auth` and
`verify-sandbox` need `/usr/bin/python3` in the project's image, and
`verify-sandbox` also needs `/usr/bin/curl`. For [TCP grants](tcp-relay.md), use
the image's own `ssh` or `telnet`.
