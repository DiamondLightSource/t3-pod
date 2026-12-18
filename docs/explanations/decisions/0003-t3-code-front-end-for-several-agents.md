# 3. Use T3 Code as the front end for Claude Code and Codex

Date: 2026-12-14

## Status

Accepted

## Context

Developers at DLS use both Claude Code and Codex. Each has its own terminal
interface, login and history. T3 Code is a server with a web interface that
drives both as providers. It gives one list of threads per project, worktrees
for parallel work, and threads that can message each other. It also has its
own GitHub features: PR lists, issue links and a Create PR button.

## Decision

Run the T3 server, Claude Code and Codex in the same container, at versions
pinned by the image and checked by SHA-256. New threads default to Auto for
both providers. The T3 window is the main way in ([ADR 6](0006-confined-chromium-window.md)).

Later (PR #55) `t3-pod claude`, `t3-pod codex`, `t3-pod shell` and
`t3-pod exec` attach to the same container from a terminal, for people who
prefer a command line. They share the session and its access.

## Consequences

- One container serves every agent and thread for a project, so there is
  one boundary to check and one set of grants.
- T3's own GitHub requests need a credential inside the pod. That led to
  the opt-in sharing of the `readonly` token
  ([ADR 8](0008-forge-brokers-with-host-keyring.md)).
- T3's Create PR button pushes with plain `git` and cannot use broker
  grants. Agents create PRs through `gh-auth` instead (issue #15).
- Upgrading T3 means rebuilding the image. Parts of the link handling
  depend on T3's markup and labels, which can change between releases.
