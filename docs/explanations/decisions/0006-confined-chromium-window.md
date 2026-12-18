# 6. Show T3 in a confined Chromium window, not the user's browser

Date: 2026-12-14

## Status

Accepted

## Context

T3's web page controls agents that can do anything the container can. The
usual way to reach it would be a port published on the host and the user's
own browser. A published port is open to every local process and user. The
user's browser also holds their logins and has full network access.

## Decision

The launcher starts Chromium on the host in its own network namespace with a
private profile per project. Its only listener is loopback. That is relayed
over a private Unix socket to `podman exec` in the inspected container,
pinned to its ID and start time. The relay runs the image's read-only `socat`,
not the container's own (commit 4357d47). No port is published.

The launcher drives the window over Chromium's private debugging pipe, not a
listening port. Web links the user clicks are handed to the desktop's
`xdg-open` after a trusted click (PR #63, PR #74). Loopback links stay in the
window. A TCP X display, as `ssh -X` sets, gets one more relay (PR #47).

## Consequences

- No host TCP port is published, and other local users cannot reach the
  relay. Processes running as you can; see [](../security-model.md).
- The window needs Chrome or Chromium on the host.
- Link handoff depends on T3's markup and English labels, and needs care
  with each T3 upgrade.
- The desktop browser that opens links is outside the workspace's network
  policy, with its own sessions.
- See [](../security-model.md).
