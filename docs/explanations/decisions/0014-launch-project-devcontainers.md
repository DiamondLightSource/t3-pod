# 14. Launch a project's own devcontainer, with t3-pod's tools mounted at /t3pod

Date: 2026-12-15 (issue #30, PR #40)

## Status

Accepted

## Context

Many DLS projects come from python-copier-template and have a devcontainer
with their build tools. Agents work best in that environment. The first
attempt built reviewed developer stages offline (PR #27), but could not run
real project devcontainers such as ibek's and was retired (commit a65a95e).

## Decision

When a project has `.devcontainer/devcontainer.json`, `t3-pod` offers it.
`--devcontainer` and `--dedicated` choose without asking.

- The pinned, checksummed devcontainer CLI runs `up` through a Podman
  wrapper. The wrapper splits `run` into create, inspect and start, allows
  only known subcommands, and execs only into the validated container. Hooks,
  features and the build behave as in VS Code.
- The container gets the same profiles and network as the dedicated image
  ([ADR 15](0015-two-runtime-profiles-and-kept-container.md)).
- The t3-pod image is mounted read-only at `/t3pod`, with T3, the agents and
  the skills. Its own loader runs the verifier and `socat`. The broker
  clients use the project image's `/usr/bin/python3`.
- Host-side code (`initializeCommand`, the build and its inputs) needs
  interactive approval, fingerprinted over the configuration, Dockerfile
  and build context. `--yes` never grants it.
- A parent `workspaceMount` is read-only unless `--writable-parent`. Project
  `runArgs` are kept, dropped or refused by rule, from a survey of 55 DLS
  devcontainers.

## Consequences

- Only python-copier-template images on x86-64 are supported.
- The host-side build and `initializeCommand` run unsandboxed, as in VS
  Code. Approve only trusted projects.
- Host networking, devices and container-engine sockets are never kept, so
  X11 and EPICS UDP discovery do not work.
- See [](../image-or-devcontainer.md) and [](../../how-to/devcontainer.md).
