# 13. Disable SELinux labelling so pods can reach the broker sockets

Date: 2026-12-15 (commit eb23654, PR #29)

## Status

Accepted

## Context

DLS workstations run RHEL 8 with SELinux enforcing. There, `container_t` is
denied connecting to the broker sockets owned by the unconfined launcher, so
every HTTPS request from the pod failed. Relabelling the socket folder,
`label=nested` and other container types were all still denied.

## Decision

Run every container with `--security-opt label=disable`, and expect it in the
launch inspection. Devcontainer `runArgs` that ask for `label=disable` or
`container_runtime_t` are accepted and replaced by t3-pod's own
`label=disable`.

## Consequences

- SELinux does not confine t3-pod containers. The other layers (rootless
  user namespace, no network, seccomp, no capabilities beyond the profile)
  remain.
- The host acceptance suite and deployment probe passed on a DLS RHEL 8
  workstation with SELinux enforcing. None of that day's denials came from
  t3-pod, Podman or the browser (issue #12).
- See [](../../how-to/deployment.md).
