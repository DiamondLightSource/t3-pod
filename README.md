# t3-pod

Run T3 Code, Codex and Claude Code in a dedicated rootless Podman
workspace. A confined Chromium window on your desktop connects to the
container without a published host port.

**Experimental.** Start with a disposable, trusted project. Treat the
mounted folder, Git metadata, terminals, T3 state and shared provider
files as accessible to the agent. By default this includes credentials,
history, settings and any `.env` in `~/.config/terminal-config`. Use
`--isolated --no-gh-auth` for a first test without those integrations.
Do not use this to isolate untrusted code on a sensitive workstation.

## Try it

Use Linux on x86-64 or ARM64, [uv](https://docs.astral.sh/uv/), local rootless Podman,
iproute2 and Chrome or Chromium. uv supplies Python 3.11 or newer if the
system Python is older. Tested on x86-64 Ubuntu 26.04 with Podman 5.7.
Keep the launcher checkout outside the project you give the agent.

```bash
git clone https://github.com/DiamondLightSource/t3-pod.git
cd t3-pod
uv tool install .
t3-pod build
project=$(mktemp -d)
git init "$project"
t3-pod --project "$project" --isolated --no-gh-auth
```

The build downloads pinned T3, Codex and Claude Code archives and checks
their SHA-256 hashes. The launcher asks before mounting the project.
The first window uses T3's one-time pairing URL. Its fragment can appear
in the browser process arguments. You can close the window without
stopping the server. Exit the original shell to stop and remove the
container. Run these commands in another terminal with the same project
path.

```bash
t3-pod verify --project "$project"
t3-pod window --project "$project"
t3-pod stop --project "$project"
```

The project defaults to the current directory. Use `shell` to skip the
window. Set `T3_POD_BROWSER` to select a Chromium-based browser. After
pulling a new version, repeat `uv tool install --force .` and `t3-pod build`.
Without installing, `./t3-pod` in the checkout runs the same launcher
with the system `python3`, which must be 3.11 or newer. See [installation and upgrades](https://github.com/DiamondLightSource/t3-pod/blob/main/docs/tutorials/installation.md)
for version matching and optional prebuilt images.

## Extra files and directories

Repeat `--mount PATH` for read-only access or `--mount-rw PATH` for host
writes with `start` or `shell`. For example, using the project above,

```bash
fixtures=$(mktemp -d)
mkdir "$fixtures/reference data" "$fixtures/results"
echo example > "$fixtures/notes.txt"
t3-pod shell --project "$project" --isolated --no-gh-auth \
  --mount "$fixtures/reference data" --mount "$fixtures/notes.txt" \
  --mount-rw "$fixtures/results"
```

Inside the container, read `/mnt/reference data` and `/mnt/notes.txt`
and write to `/mnt/results`. Review the absolute paths and access modes
before confirming. `--yes` approves all mounts. Supply the flags again on
each launch. Restart to pick up an individually mounted file replaced by
a host editor. Removing a mount does not erase copies in persistent state.

Choose existing, dedicated paths with distinct final names. Keep them
separate from each other, the project, launcher, provider profiles,
environment file and runtime state. Avoid commas, double quotes and
`..` components. The launcher scans directories and rejects symlinks,
hard-linked files and special entries such as sockets. Binds are
non-recursive. Avoid nested filesystems and host bind aliases.

Only share trusted trees that other processes cannot swap or modify
during launch. Checks are point-in-time and cannot prevent host races.
Agents can copy or send readable data over permitted connections and
change writable files on the host. Review outputs before using them.
These flags leave provider sharing and network restrictions unchanged.

## Live Ubuntu tools

On amd64, opt in at launch to add `tree` or `hello` without restarting T3.
Live tools are unavailable on ARM64 because the configured Ubuntu archives
serve amd64 packages. Other workspace features still support ARM64.
Run the second command in another **host** terminal for the same project.

```bash
t3-pod shell --project "$project" --isolated --no-gh-auth --live-tools
t3-pod install tree --project "$project"
```

Run `tree --version` in the existing workspace. The launcher appends
`/opt/live-bin` to PATH and mounts it read-only. Each session starts empty.
Normal shutdown removes the tools. A crash can leave files under host state.
Copies made in the project or persistent volumes survive.

The host downloads each tool in a fresh, unprivileged helper using the
session image, without project, provider, GitHub or T3 mounts. A dedicated
HTTPS broker allows only `archive.ubuntu.com` and `security.ubuntu.com`.
Both names must be permitted at launch and by the current HTTPS policy.
Withdrawing a name closes its open tunnels and blocks new installations
until access returns. Existing tools remain available. The helper receives
only its archive socket and has no access to TCP grants, extra mounts or
host controls. APT checks Ubuntu
archive signatures and package hashes for Resolute, updates and security.
Versions can change. Only the requested executable is published. Running
it gives it access to everything the workspace user can read or change.

Full APT installs can run maintainer scripts as root and change system
libraries, policy or verification tools. This mode skips scripts, dependency
installation, package registration and upgrades. It supports only these two
standalone commands using libraries already in the image. For other packages,
review the package and its dependencies and rebuild the image.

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

### Provider profiles

For trusted projects, launch normally with `t3-pod`. The default profile
is `~/.config/terminal-config`. The launcher creates missing provider
directories and a minimal Claude settings file. It mounts only these
entries from the profile.

| Host entry | In the workspace | Access |
| --- | --- | --- |
| `.codex/` | `/root/.codex` | Read/write |
| `.claude/` | `/root/.claude` | Read/write |
| `.claude.json` | `/root/.claude.json` | Read/write |
| `.env` if present | `/user-terminal-config/.env` | Read-only |

Existing provider logins, transcripts, hooks and skills are shared across
projects using this profile. The home directories on two different
machines are independent unless your site shares them. T3 threads and
worktrees remain in a separate volume per project.

The optional file is also available at `~/.env` and
`~/.config/terminal-config/.env` in the pod. Its contents are neither
sourced nor exported by the launcher. The host's top-level `~/.env` is
never selected automatically. A missing profile `.env` is left absent.
Restart after replacing a mounted file on the host.

```bash
t3-pod                         # shared provider profile
t3-pod --no-env-file           # share providers without the profile .env
t3-pod --env-file ~/.env       # explicitly select another read-only file
t3-pod --config-profile work   # ~/.config/t3-pod/profiles/work
t3-pod --isolated --no-gh-auth # temporary provider homes, no automatic PAT
```

**Trust every project that uses the same profile.** Agents can read
and copy all mounted secrets, including read-only files. They can edit
shared settings, hooks, scripts, skills and Git metadata that can run
code on the host or in another project. Use separate profiles for
unrelated projects. Profile paths and mounted entries must not be symlinks.

The shared `.claude.json` includes login and MCP settings. Linux prevents
atomic replacement of an individually mounted file. The bundled Claude
version falls back to writing in place. Concurrent saves can lose updates
or corrupt the file. Avoid simultaneous settings changes and restart all
sharing sessions after a host-side file replacement.

`--isolated` affects provider files only. It does not erase the project,
T3 volume or browser profile. Data already copied into those locations
may still be visible. Use a fresh project path for a clean test.

## GitHub access

The launcher includes host keyring management and shares existing
`gh-auth` profiles. On Ubuntu it uses the system Python, `python3-gi`,
`gir1.2-secret-1` and an unlocked desktop keyring. Run these commands
on the host, even without a running workspace.

```bash
t3-pod gh-auth --add readonly
t3-pod gh-auth --status
```

Choose a short-lived fine-grained PAT with public repository read access
only. Adding a name again rotates its PAT after validation. Use
`t3-pod gh-auth --delete NAME` to delete a local entry. Revoke the PAT
separately on GitHub.

At startup the launcher automatically grants the profile named
`readonly` if available. This works without a Git origin. Skip it
with `--no-gh-auth`. The broker blocks writes via this profile.
GitHub decides which repositories the token can read, including private
ones if you enabled them. No other profile is granted automatically.

Name profiles to help agents choose among them. From another **host**
terminal grant one or more existing profiles to the current workspace.
Use `--project PATH` if running outside the project's directory.

```bash
t3-pod gh-auth edit other-org
t3-pod gh-auth --list
```

Use the following inside the **container**. The image provides a small
`gh api` client supporting GET, POST and string fields via `-f`. Other
GitHub CLI subcommands and GraphQL are unavailable.

```bash
gh-auth --list
gh api repos/OWNER/REPO/issues
gh-auth readonly git fetch origin
gh-auth edit git push origin HEAD:refs/heads/my-branch
gh-auth edit gh api repos/OWNER/REPO/pulls \
  -f head=my-branch -f base=main -f title=Example
```

GitHub enforces repository access and permissions on each PAT. Names
other than `readonly` are hints and do not restrict token permissions.
The broker supports Git fetch and reads of repository metadata, issues,
pull requests, reviews, comments, check runs and commit statuses. Writes
also allow Git pushes (including force pushes and ref deletions where
GitHub permits them), creating issues and pull requests, and posting
issue or PR conversation comments. Pushes may trigger workflows.
Requests are limited to 32 MiB. Split larger pushes into smaller pushes.
Chunked uploads and Git LFS are unsupported.

**Every process in the workspace can use every active grant.** Selecting
a name is a convenience, not an approval prompt. Remove one profile grant with
`t3-pod gh-auth --remove edit` or all with `t3-pod gh-auth --clear` on
the host. Removal affects new requests. In-flight operations may complete
and downloaded data may persist. Grants expire with the workspace.

A separate Unix socket in the existing read-only bridge carries these
requests. The host constructs the upstream request and adds credentials
after checking the operation and destination. It refuses
redirects. With `--allow`, include `github.com` for Git and `api.github.com`
for REST. The same live HTTPS policy applies to broker requests and
ordinary CONNECT tunnels. Codex's inner sandbox may
block loopback connections, so try the T3 terminal if a request is blocked.

### Read pull requests from the T3 terminal

The native PR panel and watches are **not connected** to the broker.
In the pinned Linux T3 0.1.16 server, a token saved in Settings takes
precedence over `GH_TOKEN`, then `GITHUB_TOKEN`, then the CLI lookup
`gh auth token --hostname github.com`. The server builds its own
authenticated REST and GraphQL requests to `api.github.com`. PR lists,
review threads and watch updates use GraphQL. The bundled client cannot
return a token. Git URL rewriting and SSH agent forwarding cannot supply
this API authentication either.

Keep credentials out of T3 Settings, workspace files and the server
environment. Other workspace processes run under the same user and may
read those files or inherit or inspect the environment. Native support
would need a T3 credential-free transport for host-authorized operations,
including constrained read queries for GraphQL. Forwarding arbitrary
GraphQL would also allow mutation requests.

For a manual snapshot, use the host `readonly` setup above. Limit private
access to the intended repositories and grant only the read permissions
needed for pull requests, conversation comments and commit statuses.
Check runs also depend on GitHub granting the token access to Checks.
A denied request is not evidence that checks passed. No SSH agent or
write profile is required.

```bash
repo=repos/OWNER/REPO
gh api "$repo/pulls?state=open"
number=42
gh api "$repo/pulls/$number"
gh api "$repo/pulls/$number/reviews"
gh api "$repo/pulls/$number/comments"
gh api "$repo/issues/$number/comments"
# Copy the full 40-character head.sha from the PR response.
sha=REPLACE_WITH_HEAD_SHA
gh api "$repo/commits/$sha/check-runs"
gh api "$repo/commits/$sha/status"
```

The two comment lists cover inline reviews and general discussion.
Check runs and combined commit status are separate. Repeat the reads
to refresh, checking for a new head SHA after pushes. Use query parameters
such as `?per_page=100&page=2` for additional pages. This does not report
thread resolution or subscribe to changes.

## Network policy

The container has loopback only. Applications that support `HTTPS_PROXY`
can request a tunnel to a public IPv4 destination on port 443. To narrow
this to specific DNS names at launch, use an allowlist.

```bash
t3-pod shell --project "$project" \
  --allow github.com pypi.org files.pythonhosted.org
```

Quote wildcard entries such as `'*.example.org'`. They cover subdomains
only. Add any domains required by your provider. The example above
does not allow agent APIs.

From another host terminal, inspect or change a running workspace without
restarting T3. Each command prints the resulting policy.

```bash
t3-pod https --project "$project" --list
t3-pod https --project "$project" --set github.com api.github.com '*.example.org'
t3-pod https --project "$project" --remove '*.example.org'
t3-pod https --project "$project" --deny-all
t3-pod https --project "$project" --reset
```

`--set` replaces the entire list and can widen access. Use ASCII DNS names.
Matching ignores case. A wildcard matches one or more complete labels
below its suffix, excluding the suffix itself. `--remove` requires existing
entries and removes whole rules. Another matching wildcard still grants
access. To narrow unrestricted access, first use `--set` or `--deny-all`.
Removing the last rule denies all destinations. Invalid changes leave
the previous policy in force. `--reset` restores the launch list, including
unrestricted public IPv4 if launched without `--allow`.

The launcher keeps these changes in memory for this session only. Its
control socket lives outside the container mounts. CONNECT, GitHub and
the optional live tool helper share the policy. Withdrawal shuts down affected upstream sockets, including
open tunnels. Interrupted GitHub downloads may be partial even when the
response began with a success status. Already sent data and completed
actions cannot be recalled.
In-progress DNS lookups or connection attempts may finish. Changes leave
GitHub grants intact, so restoring access can reactivate their use.
Use the host `verify` command for the current PyPI expectation. Running
`verify-sandbox` directly inside the container uses the launch expectation.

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
outstanding.

### Optional TCP device relay (prototype)

By default there are no TCP device grants. From a **host** terminal, inspect
the running project and grant one numeric IPv4 address and TCP port. Replace
the documentation address below with an approved endpoint.

```bash
t3-pod tcp --project "$project"
t3-pod tcp --project "$project" --grant 192.0.2.1:5000
```

In the workspace, choose an unused loopback port and leave this running
while the client uses `127.0.0.1:9500`. The Unix socket name uses a hyphen
between the address and port.

```bash
socat TCP-LISTEN:9500,bind=127.0.0.1,reuseaddr,fork UNIX-CONNECT:/egress/tcp-192.0.2.1-5000
```

Withdraw access on the host to close active streams and remove the socket.
Stop the local listener with Ctrl-C. Restarting the workspace drops grants.

```bash
t3-pod tcp --project "$project" --revoke 192.0.2.1:5000
```

Any workspace process can exchange arbitrary bytes with the granted service
from the host's network identity. **Granting the host's own LAN or bridge
address can expose host services to every process in the workspace.**
Only approve trusted endpoints. A proxy
or forwarding service could provide wider access. The host rejects loopback,
link-local, multicast, reserved and 0/8 destinations. This separate path
adds no route and applies independently of the HTTPS allowlist. The relay
allows up to 32 connections per grant and closes on either side’s EOF or
after five minutes idle. Clients requiring TCP half-close need further testing.

## Verification

For offline host checks and site acceptance criteria, see
[Check a prospective deployment](https://diamondlightsource.github.io/t3-pod/how-to/deployment.html).

Recreate sessions started before TCP control was available to use host
verification. Run `verify-sandbox` in the container, or use the installed skill. It
lists TCP grants without probing devices and checks the current session,
including mounts, capabilities, lack of
direct routes, denied requests and a redirect to loopback. When PyPI is
excluded, its control checks for a denial instead of a successful download.
The agent shares the environment being measured. This is a diagnostic,
not an independent security audit.

<!-- README only content -->

## Development

For a worked T3 issue-to-PR example and setup instructions, see the
[repository-local pr-super-cycle skill](.agents/skills/pr-super-cycle/SKILL.md).

```bash
uv sync
uv run pytest
uv run pyright src tests
uv run pre-commit run --all-files
uv run --locked t3-pod build
uv run --locked python -m tests.relay_smoke
uv run --locked python -m tests.providers
uv run --locked python -m tests.smoke
```

The relay smoke test uses a disposable rootless workspace and substitutes
a host loopback echo fixture for the approved address.

The offline provider test runs two workspaces against a disposable
profile. It checks Claude skill discovery, concurrent writes, file
replacement, recreation and isolation with a loopback model fixture.

The opt-in smoke test runs a real T3 server and Codex with a scripted
local model. It checks a worktree edit and test, branch naming,
browser pairing and reopening, broker shutdown, cross-project provider
history, optional read-only file access, and persistence after recreation.
It requires live PyPI access and a supported local browser.
It needs no provider login. No live model inference is tested.

For the browser-free, two-image test and manual release checks, see
[Check workspace migration](docs/how-to/migration.md).
