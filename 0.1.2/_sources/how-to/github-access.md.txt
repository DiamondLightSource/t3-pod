# Give a workspace GitHub access

The launcher includes host keyring management and shares existing
`gh-auth` profiles. It uses the system Python and an unlocked desktop
keyring, with `python3-gi` and `gir1.2-secret-1` on Ubuntu, or
`python3-gobject` and `libsecret` on RHEL. Run these commands on the host,
even without a running workspace.

```bash
t3-pod gh-auth --add readonly
t3-pod gh-auth --saved
```

Use a short-lived public read-only PAT. Other profiles require fine-grained
PATs. For `readonly`, you can also use a classic PAT with **no scopes**.
After an authenticated `GET /user`, an empty `X-OAuth-Scopes` header
indicates public read access for a classic PAT. Any
[scope](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps)
warrants checking. Even `public_repo` permits writes. If the header is
missing or the PAT is fine-grained, check permissions in GitHub settings.
[Endpoint requirements](https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens)
in `X-Accepted-GitHub-Permissions` cannot establish the PAT's full permissions.

## Choose whether to share readonly

Press Enter at the sharing prompt to keep the PAT in the host broker.
Existing profiles stay private by default. To let T3 discover the same PAT
across projects, answer `y` when running `t3-pod gh-auth --add readonly`.
This applies to every active `readonly` grant, including in `--isolated`
projects, when HTTPS allows `api.github.com`.

**Every process in those pods can copy the raw PAT and use all its GitHub
permissions directly, including private reads or writes.** The broker
blocks writes through `readonly`, but cannot restrict a copied PAT. Keep
write access in separate broker profiles.

Adding a saved profile again asks before replacing its PAT, which affects
every session using it. Press Enter to keep the saved PAT and change nothing.
Answer `y` to enter a new one, which is saved after validation. For `readonly`
you then choose sharing again. To disable sharing, replace it and press
Enter at the sharing prompt. `--saved` lists names.
`t3-pod gh-auth --delete NAME` deletes a local entry. Revoke the PAT
separately on GitHub to invalidate copies.

The shared `gh-auth` keyring entry remains a bare PAT. Older launchers
may only accept fine-grained PATs. t3-pod stores consent separately as a
secret digest tied to that exact PAT. Replacing it externally with a different
PAT disables sharing. Restoring the original PAT externally can restore
sharing too. Use the current launcher to rotate or delete it so consent is
cleared first. If the keyring refuses to clear consent, the change stops
and the previous grant may still work.

## Startup grants

When HTTPS allows GitHub and the host has `readonly`, each new session
grants it automatically, even without a terminal or Git origin. There is
no substitute if it is unavailable. Only additional profiles from
[host defaults](remember-launch-options.md) and the project need confirmation.

```text
t3-pod: GitHub access

  readonly (automatic)
  edit (project)

Grant these extra profiles for this session? [Y/n]
```

Press Enter to grant the extras or answer `n` to keep only automatic
access and preserve the list for next time. Without a terminal, extras
require `--yes`. Attaching never asks again. The saved launch option
`--no-gh-auth` skips all startup grants, even with `--yes`.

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
fields via `-f`. Apart from the T3 token lookup below, other GitHub CLI
subcommands and arbitrary GraphQL are unavailable.

```bash
gh-auth --list
gh api repos/OWNER/REPO/issues
gh-auth readonly git fetch origin
gh-auth edit git push origin HEAD:refs/heads/my-branch
gh-auth edit gh api repos/OWNER/REPO/pulls \
  -f head=my-branch -f base=main -f title=Example
```

Use PATCH to change an issue or PR's `title`, `body` or `state` (`open`
or `closed`). Only include fields you want to replace. On numbered issues
only, `state=closed` also accepts an optional `state_reason` of `completed`
or `not_planned`.

```bash
gh-auth edit gh api repos/OWNER/REPO/issues/41 -X PATCH -f state=closed -f state_reason=not_planned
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
Repository rules still apply. T3 never automatically selects a write grant.
If an authorized native write fails, verify the result on GitHub before
retrying via a suitable grant from `gh-auth --list`.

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
`readonly` can apply again. Removal affects new requests. In-flight
operations may complete and downloaded data may persist. Grants expire with the workspace.

A separate Unix socket in the existing read-only bridge carries these
requests. The host constructs the upstream request and adds credentials
after checking the operation and destination. It refuses
redirects. With `--allow`, include `github.com` for Git and `api.github.com`
for REST and thread operations. The same live [HTTPS policy](https-policy.md)
applies to broker requests and ordinary CONNECT tunnels. Codex's inner sandbox may
block loopback connections, so try the T3 terminal if a request is blocked.

## Use T3's native issues and pull requests

The pinned T3 server checks its saved GitHub token, then `GH_TOKEN`,
`GITHUB_TOKEN` and finally `gh auth token --hostname github.com`.
The bundled `gh` returns only an actively granted, explicitly shared
`readonly` PAT. **Do not run the lookup in a terminal or logs.** It prints
the secret. T3 makes its own requests to `api.github.com` via the HTTPS proxy.

To use this fallback, clear any saved GitHub token in T3 Settings under
Source control & issues and remove both environment overrides from the
pod's environment file. Start a fresh session with the updated image.
Try opening issues and PRs in an isolated project with the grant active.

For Settings discovery, `gh --version` identifies the restricted t3-pod shim.
`gh auth status --json hosts` reports the shared account's login from
`api.github.com/user` without printing the PAT. If T3 selects an account
with `--user`, the shim checks that login. On a mismatch, T3 retries
without `--user` and can use the shared PAT as its owner. Both checks need
live API access and an active shared grant. Broker-only profiles remain
available through `gh-auth` and do not appear in discovery.

On the host, `t3-pod gh-auth --remove readonly` stops future lookups for
that session. Use `t3-pod gh-auth readonly` to grant it again. T3 may cache
a result, so restart the session if it still shows the previous state.
Removal cannot erase downloaded data, cached credentials or separate T3
overrides. Copies can remain usable until revoked on GitHub.

## Read pull requests from the T3 terminal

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
