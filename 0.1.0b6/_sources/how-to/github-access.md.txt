# Give a workspace GitHub access

The launcher includes host keyring management and shares existing
`gh-auth` profiles. On Ubuntu it uses the system Python, `python3-gi`,
`gir1.2-secret-1` and an unlocked desktop keyring. Run these commands
on the host, even without a running workspace.

```bash
t3-pod gh-auth --add readonly
t3-pod gh-auth --saved
```

Choose a short-lived fine-grained PAT with public repository read access
only. Adding a name again rotates its PAT after validation. `--saved`
lists saved token names in the host keyring. Use
`t3-pod gh-auth --delete NAME` to delete a local entry. Revoke the PAT
separately on GitHub.

Tokens are global to your host account. Each project remembers only
profile names. Each new interactive session asks separately about proposed
grants, even when the launch options are unchanged. For example,

```text
GitHub access for t3-pod
  readonly (global default)
  edit (project)
Grant these profiles to this session? [Y/n]
```

Press Enter to grant them or answer `n` to skip **all** grants for this
session and keep the list. Attaching never asks again. `--yes` approves
the list. Without a terminal, grants require `--yes`. The saved launch
option `--no-gh-auth` skips all startup grants, even with `--yes`.

The list includes host defaults from [config.toml](remember-launch-options.md)
and project grants. If HTTPS permits GitHub and a `readonly` profile is
available, t3-pod also proposes it automatically, even without a Git origin.
The broker blocks writes via `readonly`. GitHub decides which repositories
it can read, including private ones if you enabled them.

## Grant more profiles

After `t3-pod` opens the window, use the same host terminal. Granting
applies immediately and remembers the names for this project, even if you
later replace launch flags. You can omit `--grant`. Use `--list` to see
active grants.
Use `--project PATH` if running outside the project's directory.

```bash
t3-pod gh-auth --grant edit other-org
t3-pod gh-auth --list
```

`t3-pod gh-auth --add NAME --grant` saves or rotates a token and grants
it in one command. With no running workspace it saves the token and
says that granting needs a running session.

## Use GitHub from the workspace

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
the host. This also forgets the corresponding project associations. It
leaves tokens and global defaults intact, so defaults and automatic
`readonly` can be proposed again. Removal affects new requests. In-flight
operations may complete and downloaded data may persist. Grants expire with the workspace.

A separate Unix socket in the existing read-only bridge carries these
requests. The host constructs the upstream request and adds credentials
after checking the operation and destination. It refuses
redirects. With `--allow`, include `github.com` for Git and `api.github.com`
for REST. The same live [HTTPS policy](https-policy.md) applies to broker
requests and ordinary CONNECT tunnels. Codex's inner sandbox may
block loopback connections, so try the T3 terminal if a request is blocked.

## Read pull requests from the T3 terminal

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
