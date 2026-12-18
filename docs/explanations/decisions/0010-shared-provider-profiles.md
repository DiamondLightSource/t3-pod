# 10. Share provider logins through a profile, with no per-agent isolation

Date: 2026-12-14 (commit 85f4adb); per-agent isolation declined 2026-12-16

## Status

Accepted

## Context

Signing in to Claude Code and Codex in every new container is tedious, and
users want their history and shell settings across projects. DLS developers
already keep these in `~/.config/terminal-config`, which their VS Code
devcontainers mount.

claude-sandbox hides each agent's home from the others
([claude-sandbox ADR 18](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0018-multi-agent-shadow.md)).
In t3-pod, Claude and Codex share one container and can read each other's
logins. Issue #35 asked for the same separation.

## Decision

- In the dedicated image, mount a provider profile folder read-write, by
  default `~/.config/terminal-config`. `--config-profile` picks another
  folder and `--isolated` mounts none. Devcontainers that already mount the
  folder keep it; others get only the provider files they need.
- Where the folder is mounted, mount existing `bashrc`, `zshrc`, `inputrc`
  and `.env` files read-only on top, against accidental edits.
  `--no-env-file` leaves `.env` out.
- Do not separate agents from each other. Issue #35 was closed as won't do:
  agents in one workspace work together, and the shared model is kept for
  that.

## Consequences

- Sign-in carries across projects and pods that share a profile.
- Any agent can read every login and secret in the profile, and can plant
  commands in shared shell history that the user may later run outside
  t3-pod.
- The read-only rc files guard against mistakes, not a hostile agent.
- See [](../../how-to/provider-profiles.md) and
  [](../security-model.md).
