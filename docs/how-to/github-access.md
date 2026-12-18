# Give a workspace GitHub access

You save GitHub tokens in your host keyring and grant them to a workspace by
name. A host process, the broker, adds the token to each request, so the token
itself stays out of the workspace unless you
[share `readonly`](#let-t3-show-issues-and-pull-requests).

**Every process in the workspace can use every grant.** Give each token only
the repositories and permissions it needs.

## Save and grant a token

Run these on the host. You need an unlocked desktop keyring, with `python3-gi`
and `gir1.2-secret-1` on Ubuntu, or `python3-gobject` and `libsecret` on RHEL.

```bash
t3-pod gh-auth --add readonly
t3-pod gh-auth --saved
```

Use a short-lived fine-grained token with public read-only access. `readonly`
also accepts a classic token, which should have **no scopes**. Press Enter at
the sharing prompt to keep the token on the host.

t3-pod grants `readonly` automatically at each launch, unless you use
`--no-gh-auth` or block GitHub with `--allow`. The broker never lets it write.

To let agents push or comment, save a second token under another name, such
as `edit`. It must be fine-grained. Limit it to the repositories you need, with
write access to **Contents** to push, and to **Issues** or **Pull requests** to
change those. With a session running, grant it from the project folder:

```bash
t3-pod gh-auth --add edit
t3-pod gh-auth --grant edit
t3-pod gh-auth --list
```

The grant works at once, and t3-pod remembers the name for this project. The
next launch asks before granting it again:

```text
t3-pod: GitHub access

  readonly (automatic)
  edit (project)

Grant these extra profiles for this session? [Y/n]
```

Answer `n` to skip the extras this time. Without a terminal, extras need
`--yes`. To offer a profile in every project, add it to the
[host-wide defaults](host-wide-defaults).

## Withdraw access

| Host command | Effect |
| --- | --- |
| `t3-pod gh-auth --remove edit` | Withdraw one grant and forget it for this project |
| `t3-pod gh-auth --clear` | Withdraw every grant and forget the project's list |
| `t3-pod gh-auth --delete edit` | Delete the saved token from the keyring |

Withdrawing affects new requests. One already under way may finish. Host-wide
defaults and the automatic `readonly` apply again at the next launch. Revoke
the token on GitHub to stop it working everywhere.

To replace a token, run `--add` with the same name and answer `y`. The new
token applies to every session using that name.

## Use GitHub from the workspace

Agents have a bundled skill for this, so you can usually just ask. In a
workspace terminal, put the profile name before the command:

```bash
gh-auth --list
gh api repos/OWNER/REPO/issues        # uses readonly
gh-auth readonly git fetch origin
gh-auth edit git push origin HEAD:refs/heads/my-branch
gh-auth edit gh api repos/OWNER/REPO/pulls \
  -f head=my-branch -f base=main -f title=Example
```

`gh-auth --list` prints only profile names on stdout. On stderr it names the
pod and, when no profile but `readonly` is granted, the host command that
grants one to this pod, such as
`t3-pod gh-auth --pod builder2ibek --grant NAME`. A `gh-auth NAME git ...`
for a profile this pod lacks, or a refused `gh api` call, prints the same
hint. If several pods share a folder, run that command as printed: in the
folder alone it might reach [another pod](pod-names).

T3's **Create PR** button can't use a broker grant. Ask the agent to create the
pull request, or use the commands above.

If a write fails, check GitHub before trying again, in case it went through.
Codex's own command sandbox can block these commands. If so, run them in a T3
terminal.

(github-broker-operations)=
## What the broker supports

Git fetch and push work, up to 32 MiB per request and without Git LFS. The
bundled `gh` supports only `gh api`, with the paths below and string fields
from `-f`, plus the `gh auth` lookups T3 uses to find a
[shared token](#let-t3-show-issues-and-pull-requests). `gh pr`, `gh issue` and other commands only print what to use
instead, and arbitrary GraphQL is unavailable.

Paths start with `repos/OWNER/REPO/`. `N`, `ID` and `SHA` are placeholders,
and every `SHA` is the full 40 characters.

| To read | Path |
| --- | --- |
| Repository details | `repos/OWNER/REPO` itself |
| Issues and comments | `issues`, `issues/N`, `issues/N/comments` |
| Pull requests and reviews | `pulls`, `pulls/N`, `pulls/N/reviews`, `pulls/N/comments`, `pulls/N/threads` |
| CI | `commits/SHA/check-runs`, `commits/SHA/status`, `actions/runs`, `actions/runs/ID/jobs` |
| Releases | `releases`, `releases/latest`, `releases/ID`, `releases/tags/TAG` |

Add `?per_page=100&page=2` for more results, or `?after=END_CURSOR` for
`threads`.

| To write | Path and fields |
| --- | --- |
| Open an issue or pull request | `issues` or `pulls` with GitHub's fields |
| Comment | `issues/N/comments` with `body` |
| Edit or close | `-X PATCH` on `issues/N` or `pulls/N` with `title`, `body` or `state`. Closing an issue also takes `state_reason` |
| Review | `pulls/N/reviews` with `commit_id`, `event` (`APPROVE`, `COMMENT` or `REQUEST_CHANGES`) and `body` |
| Comment on a line | `pulls/N/comments` with `commit_id`, `path`, `line` and `body`. Add `side=LEFT` for a removed line |
| Reply to a line comment | `pulls/N/comments/ID/replies` with `body` |
| Resolve a thread | `-X POST` on `review-threads/ID/resolve`, without the `repos/` prefix |
| Merge | `-X PUT` on `pulls/N/merge` with `sha` and optional `merge_method` |
| Rerun CI | `-X POST` on `actions/runs/ID/rerun`, `actions/runs/ID/rerun-failed-jobs` or `actions/jobs/ID/rerun` |
| Create a release | `releases` with `tag_name`. Add `draft=true`, or it publishes at once |

A merge needs the head commit you reviewed, and GitHub refuses it with a 409
if the branch has moved. The broker can't tell whether anyone reviewed it:

```bash
gh-auth edit gh api repos/OWNER/REPO/pulls/42/merge -X PUT \
  -f sha=REPLACE_WITH_REVIEWED_HEAD_SHA -f merge_method=squash
```

GitHub's own rules and the token's permissions still apply. A push token can
also force-push and delete branches where GitHub allows it. With `--allow`,
include `github.com` for Git and `api.github.com` for the API.

## Let T3 show issues and pull requests

T3's own issue and pull request panels can't use the broker. They can use your
`readonly` token if you share it:

1. Run `t3-pod gh-auth --add readonly` on the host and answer `y` at the
   sharing prompt.
2. In T3 Settings, under **Source control & issues**, clear any saved GitHub
   token. Remove any `GH_TOKEN` or `GITHUB_TOKEN` set in the workspace's
   environment.
3. Stop the session and run `t3-pod` again.

**Sharing lets every process in every workspace with `readonly` copy the
token**, including `--isolated` ones, and use all its permissions directly.
Keep write access in separate, unshared profiles.

To stop sharing, replace the token with `--add readonly` and press Enter at
the sharing prompt. `--remove readonly` stops new lookups in one session, but
T3 may show cached results until you restart it. Copies work until you revoke
the token on GitHub.

In the workspace, `gh auth token --hostname github.com` prints the shared token,
so don't run it where output is recorded.
