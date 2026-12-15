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
- The root filesystem is read-only. The launcher defaults to the dedicated
  image. Use `--devcontainer` to select a previously built, trusted developer
  image. The launcher skips editor hooks and imports no SSH agent.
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
