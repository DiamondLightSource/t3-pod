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
The bundled gh supports only api with GET, POST and -f string fields.
Only perform writes the user has authorized. If no suitable profile is
available, ask for a host-side grant, never a token in chat.

For a read-only PR snapshot use the default profile. List open PRs at
`repos/OWNER/REPO/pulls?state=open`, then read `pulls/NUMBER` under the
same repository. Read `pulls/NUMBER/reviews`, `pulls/NUMBER/comments` and
`issues/NUMBER/comments` for reviews, inline and conversation comments.
Use the current full head.sha for `commits/SHA/check-runs` and
`commits/SHA/status`. Refresh manually and report unavailable data.
The broker does not authenticate T3's native PR panel or watches.
