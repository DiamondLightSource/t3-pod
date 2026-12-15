# Security model and limits

t3-pod is **experimental**. Treat the mounted folder, Git metadata,
terminals, T3 state and shared provider files as accessible to the agent.
By default this includes credentials, history, settings and any `.env` in
`~/.config/terminal-config`. Do not use it to isolate untrusted code on a
sensitive workstation.

## Agent permissions

New threads default to **Auto**. Existing threads may retain their original
mode. T3, Claude and Codex run as UID and GID 1000 mapped to your host
account. The home path remains `/root` for existing thread and worktree
paths. The name of the directory does not grant root privileges.

Codex Auto applies its own workspace sandbox to shell commands. It can
block sockets before they reach the proxy. In that context the verifier
checks the inner sandbox and reports which outer tests were omitted.
Use `t3-pod verify` on the host to run the full container checks.
The read-only runtime does not support interactive system package installs.

## Access and persistence

- The agent can write the project at `/workspace`. Review scripts, Git
  hooks and configuration before running anything from it on the host.
- The project path selects the T3 volume and private browser profile.
  Moving a project changes its identity. Reusing a path reuses its state.
  T3 worktrees live in the volume. Avoid pruning them from the host.
- The root filesystem is read-only. In a project with a devcontainer the
  launcher offers it (see [below](#project-devcontainers)); otherwise it uses
  the dedicated image. It imports no SSH agent.
- Provider files are shared through a profile. See
  [](../how-to/provider-profiles.md) for what is mounted and who must be
  trusted.
- [Extra mounts](../how-to/mount-extra-paths.md) and
  [GitHub grants](../how-to/github-access.md) are visible to every process
  in the workspace.

## Network boundary

The container has loopback only. Proxy-aware clients reach public IPv4
destinations on port 443 through a host CONNECT broker, subject to the
live [HTTPS policy](../how-to/https-policy.md).

The host broker resolves each name and rejects literal addresses,
non-global or multicast IPv4 answers and addresses on non-default host
routes. It checks all IPv4 answers and connects by numeric address.
IPv6, direct DNS, SSH and ordinary HTTP have no forwarding path.
The browser has a separate network namespace and a private relay pinned
to the inspected container ID and start time.

CONNECT limits destinations, not content. A tunnel can carry arbitrary
traffic to an approved endpoint. DNS queries can disclose data. Shared
hosting, public relays, route changes and globally addressed internal
services behind a default route need additional site policy. Browser
network confinement does not protect a desktop against another process
running as the same user. SELinux does not confine the containers:
labelling is disabled so they can reach the host broker sockets. Launch
has been checked on a DLS RHEL 8 workstation with enforcing SELinux, but
full deployment validation there and on production networks is still
outstanding. See [](../how-to/deployment.md).

The optional [TCP device relay](../how-to/tcp-relay.md) is a separate,
host-granted path that applies independently of the HTTPS allowlist.

## Project devcontainers

A [project devcontainer](../how-to/devcontainer.md) gets the same network
boundary, read-only root and dropped capabilities as the dedicated image.

It runs as the image's uid-1000 user mapped to your account, like the
dedicated image. To load python-copier-template's root-only shell setup,
t3-pod copies the image's `/root/terminal-config` into that user's home
and adds the same hooks to its `.bashrc` and `.zshrc`. Container root
reads `/root` for this copy; under this mapping container root is an
unrelated subordinate uid with no capabilities.

The experimental `--devcontainer-root` mode runs as root instead, as
rootless devcontainers do in VS Code. Root in the default rootless mapping
is your own account:

- Escaping the container still lands as your unprivileged host user, and
  mounts are writable as that user in both modes.
- The devcontainer CLI's root shell is your account.
- Claude Code refuses full-access mode as root, so `IS_SANDBOX=1` is set.
- Codex's command sandbox does not work (see the limitations below).

Before the container starts, the launcher inspects it and refuses to start
it unless all of these hold:

- no network, and a read-only root filesystem;
- private PID and IPC namespaces;
- no privileges, devices or added capabilities;
- security options exactly `no-new-privileges` and `label=disable`;
- user 1000:1000 with the keep-id mapping, or for root mode, root in the
  default rootless mapping with no other user namespace;
- only the expected tmpfs mounts, and the t3-pod label;
- exactly the approved mounts.

The same checks apply when the devcontainer CLI restarts an existing
container. The CLI's own Podman calls are limited to a short allowlist,
and it can exec only into the validated container as its remote user.

Risks to accept before using it:

- **Host-side code.** `initializeCommand` and the image build run on the
  host, unsandboxed and with network access, as in VS Code. Approval covers
  `devcontainer.json`, the rest of `.devcontainer/` and the Dockerfile.
  It does **not** cover:
  - a script that `initializeCommand` runs from the workspace, which the
    agent can edit between launches (python-copier-template's
    `initializeCommand` is only a `mkdir`);
  - other files in the build context.

  Review those yourself, and approve only trusted projects.
- **Parent workspace mounts.** A `workspaceMount` of the parent folder, as in
  ibek, is mounted read-only, and only the project is writable. With
  `--writable-parent`, every sibling folder becomes writable by the agent.
  That includes other projects' `.git/hooks`, `.devcontainer`, `.vscode`
  and `.claude` settings, which run on the host outside t3-pod. The launcher
  then refuses only when the parent contains t3-pod itself, its
  configuration, state or the terminal-config folder.
- **Merged `runArgs`.** Project `runArgs` are kept, dropped or refused by
  rule. Host networking and devices are never kept, so X11 and EPICS Channel
  Access workflows do not work yet
  ([t3-pod#33](https://github.com/DiamondLightSource/t3-pod/issues/33)).
  Environment settings and extra mounts from `runArgs` get the same review
  as the configuration's own, and host container-engine sockets are refused.

Known limitations:

- Only python-copier-template images are supported
  ([#31](https://github.com/DiamondLightSource/t3-pod/issues/31)), and only
  on x86-64.
- In `--devcontainer-root` mode, Codex's command sandbox (bubblewrap) cannot
  set up its user namespace (`bwrap: setting up uid map: Operation not
  permitted`), so sandboxed Codex commands fail. It works for the uid-1000
  user in the default mode and in the dedicated image.
- The uv-managed Python lives in the tmpfs home and is downloaded again by
  the setup hooks at each launch.
- The `gh` and `gh-auth` clients need `/usr/bin/python3` in the project image.
- TCP grants need the workspace image's `socat`, run through its loader.
- `t3-pod verify` checks only the dedicated image.
- The T3 log in the state directory is rewritten at each launch, but grows
  without limit during a session.
