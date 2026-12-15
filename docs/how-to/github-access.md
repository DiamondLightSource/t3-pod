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
`gh api` client supporting GET, POST, PATCH, merge-only PUT and string
fields via `-f`. Other GitHub CLI subcommands and arbitrary GraphQL are unavailable.

```bash
gh-auth --list
gh api repos/OWNER/REPO/issues
gh-auth readonly git fetch origin
gh-auth edit git push origin HEAD:refs/heads/my-branch
gh-auth edit gh api repos/OWNER/REPO/pulls \
  -f head=my-branch -f base=main -f title=Example
```

Use PATCH to change an issue or PR's `title`, `body` or `state` (`open`
or `closed`). Only include fields you want to replace. For example,
these commands close an issue and update a PR description.

```bash
gh-auth edit gh api repos/OWNER/REPO/issues/41 -X PATCH -f state=closed
gh-auth edit gh api repos/OWNER/REPO/pulls/42 -X PATCH -f body="Updated description"
```

To [merge a pull request](https://docs.github.com/en/rest/pulls/pulls#merge-a-pull-request),
use a profile with Contents write access. After review and approval, pass
the full 40-character head SHA you reviewed. GitHub rejects a changed
head with HTTP 409. Review the new commits before trying again.

```bash
gh-auth edit gh api repos/OWNER/REPO/pulls/42/merge -X PUT \
  -f sha=REPLACE_WITH_REVIEWED_HEAD_SHA -f merge_method=squash
```

Choose `merge` (the default), `squash` or `rebase`. The broker checks the
request format. It cannot verify that anyone reviewed or approved the SHA.
Repository rules still apply. T3's native merge button uses its own credential.

## Reviews, CI and releases

Grant write access only for the operations needed. Reviews require
[Pull requests](https://docs.github.com/en/rest/pulls/reviews#create-a-review-for-a-pull-request),
reruns require [Actions](https://docs.github.com/en/rest/actions/workflow-runs#re-run-a-workflow),
and releases require [Contents](https://docs.github.com/en/rest/releases/releases#create-a-release).
Some releases also require Workflows write access.

The following examples use the named grant `edit`. Check the PR head,
run ID and repository before writing. A review records the specified
commit. It does not prevent later changes to the branch.

```bash
repo=repos/OWNER/REPO
sha=REPLACE_WITH_REVIEWED_HEAD_SHA
gh-auth edit gh api "$repo/pulls/42/reviews" -f commit_id="$sha" -f event=COMMENT -f body="Reviewed"
gh-auth edit gh api "$repo/pulls/42/comments" -f commit_id="$sha" -f path=README.md -f line=7 -f body="Clarify this"
gh-auth edit gh api "$repo/pulls/42/comments/123/replies" -f body="Done"
gh api "$repo/pulls/42/threads"
gh-auth edit gh api review-threads/THREAD_ID/resolve -X POST
```

Review events are `APPROVE`, `COMMENT` and `REQUEST_CHANGES`. Only approval
can omit the body. Line comments default to the right side of the diff.
Use `-f side=LEFT` for a removed line. The two thread commands use fixed
GraphQL operations. Take the global thread ID from the listing, checking
the first comment's URL. Page through results with `?after=END_CURSOR`.
Resolution uses the ID alone, so the grant's repository scope matters.

```bash
gh api "$repo/actions/runs?head_sha=$sha"
gh api "$repo/actions/runs/123/jobs"
gh-auth edit gh api "$repo/actions/runs/123/rerun-failed-jobs" -X POST
gh-auth edit gh api "$repo/actions/jobs/456/rerun" -X POST
gh api "$repo/releases"
gh-auth edit gh api "$repo/releases" -f tag_name=0.2.0b1 -f target_commitish="$sha" -f prerelease=true -f draft=true
```

Use `runs/123/rerun` to repeat the whole run. A rerun request only starts
work. Check the results separately. Releases also accept `name`, `body`
and `generate_release_notes`. Creating a release can create a tag and
publish immediately if you omit `draft=true`. For t3-pod, tag CI already
creates the release.

## Grant scope and withdrawal

GitHub enforces repository access and permissions on each PAT. Names
other than `readonly` are hints and do not restrict token permissions.
In addition to the operations above, the broker supports Git fetch,
repository metadata, checks and commit statuses. Write grants can also
create issues, post conversation comments and push Git refs, including
force pushes and ref deletions where GitHub permits them. Pushes may
trigger workflows.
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
for REST and thread operations. The same live [HTTPS policy](https-policy.md)
applies to broker requests and ordinary CONNECT tunnels. Codex's inner sandbox may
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

The launcher enables Node's HTTPS proxy support for T3. For native
visibility of public repositories, you can save a separate short-lived
public read-only token in T3 Settings under Source control & issues.
Treat that token as accessible to other processes running as the workspace
user. Keep write credentials in the host keyring. To rotate the read token,
replace it in Settings and revoke the old one on GitHub. To remove access,
clear it in Settings and revoke it on GitHub. Removing a broker grant
does not change T3's saved credential.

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
such as `?per_page=100&page=2` for additional pages. Read
`pulls/NUMBER/threads` for resolution status. These snapshots do not
subscribe to changes.
