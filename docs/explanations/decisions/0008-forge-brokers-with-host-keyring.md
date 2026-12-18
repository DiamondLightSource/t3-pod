# 8. Broker GitHub and GitLab with tokens kept in the host keyring

Date: 2026-12-14 (GitHub); GitLab added 2026-12-15 (PR #75)

## Status

Accepted

## Context

Agents need to fetch, push and open PRs. A token inside the container can be
copied and used anywhere. claude-sandbox keeps tokens in the container and
asks for them again after each rebuild
([claude-sandbox ADR 6](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0006-container-scoped-credentials.md)).
It picks among several tokens by trying each one
([claude-sandbox ADR 29](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0029-multiple-github-tokens.md)).

## Decision

Keep tokens on the host and add them to requests in a host broker.

- `gh-auth --add NAME` saves a token as a named profile in the desktop
  keyring (Secret Service). Only the host reads it.
- A profile is granted to a session by name, remembered per project and
  confirmed at startup. What the token may do is left to GitHub (commit
  7487cf6). There is no guessing by attempt.
- In the pod, `gh` is a small `gh-auth` client for `gh api`, and Git uses
  the broker over HTTPS. `gh-auth NAME ...` selects a write profile.
- A saved `readonly` profile is granted automatically, unless GitHub is not
  allowed or `--no-gh-auth` is given. Giving its raw token
  to T3, for T3's own GitHub features, is a separate opt-in (PR #71).
- GitLab gets the same model: session grants for one host name, with
  routes that could reveal runner tokens refused (PR #75).

## Consequences

- Tokens of named write profiles never enter the container. Grants are
  visible to every process in the pod, but can be revoked from the host.
- A shared `readonly` token can be copied, with whatever permissions it
  really has: the name doesn't make it read-only. Revoking it on GitHub is
  the only way to stop copies.
- T3's Create PR button cannot use broker grants (issue #15).
- The brokers refuse requests from a browser, so the preview browser cannot
  use them (PR #105).
- See [](../../how-to/github-access.md) and [](../../how-to/gitlab-access.md).
