# 11. Ship agent skills in the image

Date: 2026-12-14

## Status

Accepted

## Context

Agents need to know how to check the sandbox and how to use the GitHub
broker. A skill is the natural way to tell them. claude-sandbox binds its
skills read-only and never copies them into the user's config
([claude-sandbox ADR 24](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0024-shipped-skills.md)).
In t3-pod the user's `~/.claude` comes from a shared profile
([ADR 10](0010-shared-provider-profiles.md)), so writing there would leak
into every other pod and devcontainer.

## Decision

Bake the `verify-sandbox` and `gh-auth` skills into the image under
`/etc/codex/skills`. Claude sees them through its managed directory,
`/etc/claude-code/.claude/skills`. Codex sees them through links in
`~/.agents/skills`.

Devcontainers get the same files from the image mounted read-only at
`/t3pod` (commit 4115ad5).

Skills for developing a project, such as `pr-super-cycle`, stay in that
project's repository. They are not shipped.

## Consequences

- Shipped skills always match the image version. Agents cannot edit them
  under `--strict` or in a devcontainer. In the default dedicated container
  the root is writable, so they can, until the container is recreated.
- The user's own skills directories are left alone.
- Adding a skill means a new image release.
