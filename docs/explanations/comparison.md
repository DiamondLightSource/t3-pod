# Choosing between claude-sandbox and t3-pod

Use **claude-sandbox** if your project depends on devcontainers other than
python-copier-template ones, Pi, or tools that need direct internet access. Use
**t3-pod** to try T3 Code in a dedicated workspace where the host controls
outbound HTTPS connections and holds GitHub tokens.

This comparison describes the dedicated images and launchers in December
2026. Both run under rootless Podman. The most important difference is
which processes share the network restrictions.

## What changes for the developer

| Capability | claude-sandbox | t3-pod |
| --- | --- | --- |
| Default launch | Claude Code CLI | T3 server and confined browser |
| Agents | Claude Code, Codex and Pi | Claude Code and Codex |
| Terminal use | `claude-sandbox`, `claude-sandbox codex`, `shell` | `t3-pod claude`, `t3-pod codex`, `t3-pod shell`, `t3-pod exec`; any number of terminals attach to the session |
| T3 Code | Not bundled since 5.5.0-beta.1 (moved to t3-sandbox) | Included, new threads default to Auto |
| First browser pairing | Enter the terminal code | Automatic via one-time URL |
| Project devcontainer | Install inside a compatible devcontainer | Launches python-copier-template devcontainers, including their hooks, with the same profiles and tools from the image (replaces the offline developer stage) |
| Extra host paths | `--mount` and `--mount-rw` | Inspected `--mount` and `--mount-rw` paths under `/mnt` |
| User | Root in the outer container | Root with six capabilities by default; uid 1000 with none with `--strict` |
| System packages | Install in the outer container shell | `apt install` by agents or the shell through the HTTPS broker; read-only system with `--strict` |
| Container lifetime | Reused until recreated | Kept per project and recreated when the version, image or launch options change, or by `t3-pod reset`; removed at exit with `--strict` |
| T3 threads and worktrees | Per-project volume | Per-project volume |
| Provider history | Shared across projects, filtered by agent | Shared by default, named or temporary profiles available |
| GitHub access | Project container stores forge credentials | Host keyring and named grants per session |
| Verification | `claude-sandbox verify` | `t3-pod verify` or `verify-sandbox` in the pod |
| Linux image architectures | x86-64 and ARM64 | x86-64 and ARM64 (experimental) |
| Distribution | PyPI and prebuilt image | PyPI, with the GHCR image pulled at first launch or a local `t3-pod build` |

## Where network restrictions apply

| Network behaviour | claude-sandbox | t3-pod |
| --- | --- | --- |
| Boundary | Agent jail inside the container | Entire workspace container, including its shell |
| Outbound path | Private network namespace with `pasta` and route filtering | Loopback only, with a host HTTPS CONNECT broker |
| Tunnel device | Requires `/dev/net/tun` | No tunnel device |
| Public internet | General internet access from the jail | Proxy-aware clients can request public IPv4 destinations on port 443 |
| Internet controls | Route filtering | Live HTTPS hostname policy, subject to address and route checks |
| Explicit LAN device access | `allow-ip` grants access to an individual IP | `--allow-ip` grants transparent TCP to an IPv4 address, range or host name, optionally by port |

For example, a tool that opens a direct SSH connection to a public Git
server can use the general internet path in the claude-sandbox jail.
In t3-pod it has no external route. For GitHub, use the named Git helper
over HTTPS. The host broker adds the selected credential. GitHub decides
which repositories it can access. The bundled `gh api` can read PRs,
check runs and commit statuses with suitable grants. These are manual
snapshots. Native T3 PR views and watches require separate authentication.

The t3-pod allowlist filters destination names. It cannot enforce URL paths
inside a TLS tunnel. Globally addressed internal services reached through a
default route need additional site policy. Verify the network assumptions
at the deployment site before relying on them.

## Explicit LAN device access at DLS

A workspace sometimes needs to reach one approved instrument while
other LAN devices remain unreachable. The
[claude-sandbox configuration](https://diamondlightsource.github.io/claude-sandbox/reference/configuration.html)
supports a whole-device exception by IP address. In t3-pod, adding a
hostname to `--allow` still applies the LAN exclusions.

t3-pod's `--allow-ip` grants TCP to approved IPv4 addresses, ranges or
host names, optionally limited to ports. Clients use the device's real
address or name unchanged; the host checks each connection against the
grants and makes it, so the pod still has no LAN route. The host can grant
and withdraw access during a session. UDP, broadcast and multicast
discovery, such as EPICS Channel Access name searches, are not covered. See
[](../how-to/tcp-relay.md).

## What persists across projects

With the default t3-pod profile, both agents can read and modify the same
Claude and Codex settings, credentials and transcripts. They can also read
the profile's optional `.env` file. A read-only mount prevents changes to
that file but allows its contents to be copied. Use `--no-env-file` to
keep shared history without sharing the file.

For a clean trial, use a fresh project directory and
`--isolated --no-gh-auth`. Switching profiles alone preserves existing T3
threads, worktrees and browser state. In either launcher, review changes
to project scripts and Git configuration before running them on the host.

See the [claude-sandbox architecture](https://diamondlightsource.github.io/claude-sandbox/explanations/architecture.html)
and [container guide](https://diamondlightsource.github.io/claude-sandbox/how-to/use-the-container-image.html)
for details of its jail and shared state. The [t3-pod security model](security-model.md)
and [verification guide](../how-to/verify-workspace.md) cover t3-pod's
launch options and checks.
