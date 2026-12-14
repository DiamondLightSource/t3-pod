# t3-pod

Run T3 Code, Codex and Claude Code in a dedicated rootless Podman
workspace. A confined Chromium window on your desktop connects to the
container without a published host port.

**Experimental.** Start with a disposable, trusted project. Treat the
mounted folder, Git metadata, terminals, T3 state and logins
as accessible to the agent. Do not use this to
isolate untrusted code on a sensitive workstation.

## Try it

Use Linux x86-64, Python 3.11 or newer, local rootless Podman, iproute2
and Chrome or Chromium. Tested on Ubuntu 26.04 with Podman 5.7.
Keep the launcher checkout outside the project you give the agent.

```bash
git clone https://github.com/DiamondLightSource/t3-pod.git
cd t3-pod
./t3-pod build
project=$(mktemp -d)
git init "$project"
./t3-pod --project "$project"
```

The build downloads pinned T3, Codex and Claude Code archives and checks
their SHA-256 hashes. The launcher asks before mounting the project.
The first window uses T3's one-time pairing URL. Its fragment can appear
in the browser process arguments. You can close the window without
stopping the server. Exit the original shell to stop and remove the
container. Run these commands from the same checkout in another terminal
with the same project path.

```bash
./t3-pod verify --project "$project"
./t3-pod window --project "$project"
./t3-pod stop --project "$project"
```

The project defaults to the current directory. Use `shell` to skip the
window. Set `T3_POD_BROWSER` to select a Chromium-based browser. For a
standalone installation from this checkout, use `uv tool install .` and
run `t3-pod`. The wheel includes the image build files.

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
- The launcher imports no host account directories or SSH agent. Sign
  in separately inside the workspace if needed. The home directory
  outside `/root/.t3` is temporary. Do not assume session data or secrets
  copied to project files, logs or threads disappear on exit.
- The root filesystem is read-only. Tools can write to temporary storage
  and the project. The current version supports a dedicated image only.
  It does not execute project devcontainer hooks.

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

On interactive startup, `t3-pod` and `t3-pod shell` show the local GitHub
origin. On approval, the automatic `readonly` profile grants the
`default` alias read access across **all public GitHub repositories**,
including dependencies owned by other organisations. Public Git reads
are anonymous. The broker checks repository visibility before authenticated
REST reads. Use a public-only PAT because visibility could change between
the check and the read. Write grants always require a separate command.
Use `--no-gh-auth` to skip automatic access.

The launcher remembers the last successfully granted repository in host
project state. With `--yes`, only a matching previously confirmed origin
qualifies. A missing profile, unrecognised or ambiguous origin, or an
allowlist excluding both GitHub endpoints leaves the session ungranted.
Origin detection supports standard Git checkouts with HTTPS or SSH
GitHub URLs. For linked worktrees or other profiles, grant access manually.

From a second **host** terminal, select the running project's directory
with `--project` or run these commands from that directory. Replace
`readonly` and `edit` with existing host profile names.

```bash
t3-pod gh-auth readonly --default --repo OWNER/REPO  # narrow the default
t3-pod gh-auth edit --write --repo OWNER/REPO --repo OWNER/DEPENDENCY
t3-pod gh-auth --list
```

Use the following inside the **container**. The image provides a small
`gh api` client supporting GET, POST and string fields via `-f`. Other
GitHub CLI subcommands and GraphQL are unavailable.

```bash
gh api repos/OWNER/REPO/issues
gh-auth default git fetch origin
gh-auth edit git push origin HEAD
gh-auth edit gh api repos/OWNER/REPO/pulls -f head=my-branch -f base=main -f title=Example
```

The default alias is always read-only. Repeat `--repo` to select multiple
repositories for the same PAT. The same access mode applies to each.
GitHub must also permit the operation on each selected repository.
Granting the same alias again replaces its scope. Reads cover Git fetch,
repository metadata, issues, pull requests and their comments. Writes
also allow Git pushes (including force pushes and ref deletions where
GitHub permits them), creating issues and pull requests, and posting
issue or PR conversation comments. Pushes may trigger workflows.
Requests are limited to 32 MiB. Git LFS is unsupported.

**Every process in the workspace can use every active grant.** Selecting
a name is a convenience, not an approval prompt. Remove one alias with
`t3-pod gh-auth --remove edit` or all with `t3-pod gh-auth --clear` on
the host. Removal affects new requests. In-flight operations may complete
and downloaded data may persist. Grants expire with the workspace.

A separate Unix socket in the existing read-only bridge carries these
requests. The host constructs the upstream request and adds credentials
after checking the operation, repository and destination. It refuses
redirects. With `--allow`, include `github.com` for Git and `api.github.com`
for REST. This policy covers brokered access only. Ordinary HTTPS tunnels
remain subject to their own destination rules. Codex's inner sandbox may
block loopback connections, so try the T3 terminal if a request is blocked.

## Network policy

The container has loopback only. Applications that support `HTTPS_PROXY`
can request a tunnel to a public IPv4 destination on port 443. To narrow
this to specific DNS names at launch, use an allowlist.

```bash
./t3-pod shell --project "$project" --allow github.com pypi.org files.pythonhosted.org
```

Quote wildcard entries such as `'*.example.org'`. They cover subdomains
only. Add any domains required by your provider. The example above
does not allow agent APIs.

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
running as the same user. RHEL, SELinux and production networks have
not been validated.

## Verification

Run `verify-sandbox` in the container, or use the installed skill. It
checks the current session, including mounts, capabilities, lack of
direct routes, denied requests and a redirect to loopback. When PyPI is
excluded, its control checks for a denial instead of a successful download.
The agent shares the environment being measured. This is a diagnostic,
not an independent security audit.

<!-- README only content -->

## Development

```bash
uv sync
uv run pytest
uv run pyright src tests
uv run pre-commit run --all-files
./t3-pod build
uv run python -m tests.smoke
```

The opt-in smoke test runs a real T3 server and Codex with a scripted
local model. It checks a worktree edit and test, branch naming,
browser pairing and reopening, broker shutdown, and persistence after
recreation. It requires live PyPI access and a supported local browser.
It needs no provider login. No live model inference is tested.
