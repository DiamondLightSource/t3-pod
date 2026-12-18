# 17. Remember launch options on the host and ask when access changes

Date: 2026-12-15 (issue #39, PR #54; startup grant confirmation in PR #62)

## Status

Accepted

## Context

Every launch needed its options again, and live grants ended with the
session. With kept containers
([ADR 15](0015-two-runtime-profiles-and-kept-container.md)) this was worse:
a plain `t3-pod` after a launch with `--mount` counted as a change and
recreated the container, losing its packages.

claude-sandbox reads its configuration only from places the agent cannot
write
([claude-sandbox ADR 12](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0012-untrusted-workspace.md)).
The same risk applies here: a file in the project could widen the next
launch.

## Decision

- Save each project's last launch options in its host state folder, out of
  the agent's reach. A launch without options reuses them. Any launch option
  replaces them all.
- `~/.config/t3-pod/config.toml` adds host-wide lists (`allow`, `allow-ip`,
  `mount`, `mount-rw`, `gh-auth`) to every launch.
- Ask for approval when the access summary differs from the last approved
  launch, including reductions: HTTPS hosts, TCP grants, forwards, mounts,
  `--writable-parent`, the profile and provider settings. Extra GitHub grants
  are confirmed separately.
- Replacing launch options keeps the remembered GitHub profile grants.
- At exit, an interactive foreground session offers to keep HTTPS rules, TCP
  grants and forwards changed during it. Desktop sessions' changes expire.
  Remembered GitHub grants are confirmed at startup.
- No committed per-project file. It would need fingerprinted approval like
  `devcontainer.json`.

## Consequences

- Repeat launches are quiet and reuse the kept container.
- `t3-pod reset` forgets the saved options.
- `t3-pod status` (PR #102) shows everything in force or planned.
- See [](../../how-to/remember-launch-options.md).
