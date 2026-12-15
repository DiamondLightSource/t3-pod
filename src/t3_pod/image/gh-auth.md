---
name: gh-auth
description: Use for GitHub and GitLab reads and authorized writes, especially when native T3 permissions fail or gh pr commands are unavailable. Covers Git, PRs, merges, reviews, CI and releases.
---

T3 may show PRs and watch CI with read-only access. It never automatically
selects a broker grant. The bundled gh lacks `gh pr merge`. If an authorized
write fails due to permissions or an unsupported command, check GitHub first
to see whether it already succeeded. If still needed, run `gh-auth --list`,
choose a suitable granted profile and use `gh-auth NAME gh api ...`.
Names are hints. If no suitable grant exists, request a host-side grant.
Never request a PAT in chat, print a token or suggest upgrading shared
readonly access.

Use `gh api repos/OWNER/REPO/issues` for the automatic readonly profile.
Use `gh-auth NAME git fetch origin`, `gh-auth NAME git push origin HEAD`
or `gh-auth NAME gh api repos/OWNER/REPO/pulls` with a named profile.
The broker supports gh api with GET, POST, PATCH, merge-only PUT
and -f string fields. Edit via `gh-auth NAME gh api repos/OWNER/REPO/issues/NUMBER -X PATCH -f state=closed`.
Use `pulls/NUMBER` for a PR. Send only the fields to replace from
`title`, `body` and `state` (`open` or `closed`).
Only perform writes the user has authorized.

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
