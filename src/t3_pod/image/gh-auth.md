---
name: gh-auth
description: "Use for GitHub issues, PRs, Git, reviews, merges, CI, releases and GitLab. Before pushing or creating, updating or merging a PR in a t3-pod, read this and use the broker: T3's own pull_request_create, pull_request_merge and similar write tools can't use broker grants. Try the broker quietly on GitHub app reconnect prompts or if gh pr is unavailable."
---

The GitHub app, T3 and the workspace broker authenticate independently.
Keep using native reads and CI watches where available. If the app asks
to reconnect, try the broker quietly first. Suggest reconnecting only
when the requested operation needs the app.

Only perform writes the user has authorized, and go straight to the broker
for them. T3's write tools can't use broker grants, so don't try them first,
even if T3's instructions prefer them: `pull_request_create`,
`pull_request_update`, `pull_request_merge`, `pull_request_respond`,
`pull_request_review`, `create_issue`, `comment_on_issue`,
`set_issue_state` and `ci_rerun`. The exception is when the user says they
signed T3 in to GitHub with write access. T3's read, link and watch tools
are fine.

The bundled gh lacks `gh pr`, including `gh pr merge`, and `--jq`, so pipe
JSON to `python3 -c`. After any write
attempt, check GitHub before retrying. Retry only if the action is still
needed. Report uncertain outcomes and stop.

Run `gh-auth --list`, choose a suitable granted profile and use
`gh-auth NAME gh api ...`. Names are hints. The broker blocks writes
through `readonly`. If no granted profile can write, post nothing. Tell the
user which access is missing and to run the host command that `gh-auth`
prints on stderr, with the name of a saved profile that can write to the
repository. It names this pod, as in:

```bash
t3-pod gh-auth --pod NAME-OF-THIS-POD --grant NAME
```

`t3-pod gh-auth --saved` on the host lists saved names. Don't suggest adding
a T3 project or reconnecting the GitHub app, as neither gives the broker
write access. Never request a PAT in chat, print a token or suggest upgrading shared
readonly access. Report the resulting link without narrating routine
permission failures.

Use `gh api repos/OWNER/REPO/issues` for the automatic readonly profile.
Use `gh-auth NAME git fetch origin`,
`gh-auth NAME git push origin HEAD:refs/heads/BRANCH`
or `gh-auth NAME gh api repos/OWNER/REPO/pulls` with a named profile.
gh-auth routes SSH and HTTPS GitHub URLs to the broker, so an SSH `origin`
works. Plain `git` to an SSH `origin` fails. Branches T3 creates track
`main`, so a bare `git push` can target `main`: always push with an explicit
refspec, here and in any push command you give the user for the host. A push that changes
`.github/workflows` needs the token's Workflows permission, so check with
the user before unattended work that depends on one. To create a PR:

```bash
sha=$(git rev-parse HEAD)
gh-auth NAME git push origin "$sha:refs/heads/BRANCH"
gh-auth NAME gh api repos/OWNER/REPO/pulls -f head=BRANCH -f base=main -f title=TITLE -f body=BODY
```

Check that `head.sha` in the reply equals `$sha`, then link the PR with
`link_pull_request` if that tool is available.

The broker supports gh api with GET, POST, PATCH, merge-only PUT
and `-f` string fields. It allows a fixed list of calls. Known refusals:
`issues/comments/ID` (read `issues/NUMBER/comments`), editing a release
(give the user the text to paste) and repositories whose name starts with
a dot, such as `.claude` (the user pushes and pulls on the host).
These examples create and close an issue.

```bash
gh-auth NAME gh api repos/OWNER/REPO/issues -X POST -f title=TITLE -f body=BODY
gh-auth NAME gh api repos/OWNER/REPO/issues/NUMBER -X PATCH -f state=closed -f state_reason=not_planned
```

PATCH accepts `title`, `body` and `state` (`open` or `closed`) on
`issues/NUMBER` and `pulls/NUMBER`. Only issue closes accept the optional
`state_reason` (`completed` or `not_planned`).

For a read-only PR snapshot use the default profile. List open PRs at
`repos/OWNER/REPO/pulls?state=open`, then read `pulls/NUMBER` under the
same repository. Read `pulls/NUMBER/reviews`, `pulls/NUMBER/comments` and
`issues/NUMBER/comments` for reviews, inline and conversation comments.
Use the current full head.sha for `commits/SHA/check-runs` and
`commits/SHA/status`. Refresh manually and report unavailable data.
The owner can opt into sharing the GitHub readonly PAT with T3 and pod processes.

For an explicitly authorized merge, verify review and green CI, respect
branch protections and use the full
reviewed head SHA in `gh-auth NAME gh api repos/OWNER/REPO/pulls/NUMBER/merge -X PUT -f sha=SHA`.
Optionally add `-f merge_method=squash` or `-f merge_method=rebase`.
On HTTP 409 stop and review the changed head. Verify the merge on GitHub.

For authorized writes use `gh-auth NAME gh api` with the repository prefix
`repos/OWNER/REPO/`. Supply fields with `-f` or use `-X POST` without fields.

- `pulls/N/reviews` takes commit_id, event (COMMENT, REQUEST_CHANGES or
  APPROVE) and body. Inline `pulls/N/comments` take commit_id, path, line
  and body. Reply at `pulls/N/comments/ID/replies` with body.
- Read `pulls/N/threads` and check the URL before resolving with
  `review-threads/ID/resolve` (global ID, no repository prefix).
- Read `actions/runs?head_sha=SHA` and `actions/runs/ID/jobs`. POST to
  `actions/runs/ID/rerun-failed-jobs`, `actions/runs/ID/rerun` or
  `actions/jobs/ID/rerun`. Check the new result.
- `releases` accepts tag_name, target_commitish, name, body, draft,
  prerelease and generate_release_notes. Use draft=true unless authorized
  to publish. Check for existing tag-based automation first.

For GitLab use `glab list` to see active grants. The bundled client supports
`glab api projects/123/merge_requests` and `glab git fetch origin`.
Put `--hostname HOST` and `--profile NAME` before the command for a
self-managed instance or named grant. Only push when authorized.
