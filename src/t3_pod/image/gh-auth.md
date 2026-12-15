---
name: gh-auth
description: Use the workspace GitHub broker for Git fetch, push and GitHub API requests.
---

Run `gh-auth --list` to discover active profile names. Names are hints
from the user. Choose the relevant profile for the requested task.
GitHub applies each token's permissions. Tokens stay on the host.

Use `gh api repos/OWNER/REPO/issues` for the automatic readonly profile.
Use `gh-auth NAME git fetch origin`, `gh-auth NAME git push origin HEAD`
or `gh-auth NAME gh api repos/OWNER/REPO/pulls` with a named profile.
The bundled gh supports only api with GET, POST, PATCH, merge-only PUT
and -f string fields. Edit via `gh-auth NAME gh api repos/OWNER/REPO/issues/NUMBER -X PATCH -f state=closed`.
Use `pulls/NUMBER` for a PR. Send only the fields to replace from
`title`, `body` and `state` (`open` or `closed`).
Only perform writes the user has authorized. If no suitable profile is
available, ask for a host-side grant, never a token in chat.

For a read-only PR snapshot use the default profile. List open PRs at
`repos/OWNER/REPO/pulls?state=open`, then read `pulls/NUMBER` under the
same repository. Read `pulls/NUMBER/reviews`, `pulls/NUMBER/comments` and
`issues/NUMBER/comments` for reviews, inline and conversation comments.
Use the current full head.sha for `commits/SHA/check-runs` and
`commits/SHA/status`. Refresh manually and report unavailable data.
The broker does not authenticate T3's native PR panel or watches.

For an explicitly authorized merge, verify green checks and use the full
reviewed head SHA in `gh-auth NAME gh api repos/OWNER/REPO/pulls/NUMBER/merge -X PUT -f sha=SHA`.
Optionally add `-f merge_method=squash` or `-f merge_method=rebase`.
On HTTP 409 stop and review the changed head. Confirm the PR was merged.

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
