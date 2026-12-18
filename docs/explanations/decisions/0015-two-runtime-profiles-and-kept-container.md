# 15. Two runtime profiles: a kept root container by default, --strict on request

Date: 2026-12-15 (issue #30, PR #40)

## Status

Accepted. Supersedes [ADR 7](0007-hardened-ephemeral-container.md).

## Context

The read-only, non-root container of ADR 7 could not install packages. The
devcontainer work settled the user and capabilities in several steps on
issue #30:

- Root, because python-copier-template images set up the shell for root.
- Then uid 1000, because Codex's bubblewrap could not map uid 0 as root.
- Then root again, once `SETFCAP` was found to fix that. RHEL 8 backported
  the kernel rule that mapping uid 0 needs `CAP_SETFCAP`.

## Decision

One module defines two profiles for both the dedicated image and
devcontainers. Each has its own launch inspection.

- **Default:** root in the default rootless mapping (the host user), a
  writable root and exactly `CHOWN DAC_OVERRIDE FOWNER SETUID SETGID
  SETFCAP`. The five besides `SETFCAP` are the measured minimum for
  `apt-get install`, which goes through the HTTPS broker. The container is
  kept: stopped at exit and started again after the same inspection. It is
  recreated when the t3-pod version, image, baked options, devcontainer
  configuration or Dockerfile change. Other build-context changes don't
  trigger it. `t3-pod reset` removes it.
- **`--strict`:** keep-id uid 1000, a read-only root, no capabilities, and
  removal at exit.

Both keep no network, `no-new-privileges`, seccomp, private PID and IPC, and
no devices. Keeping the container replaced an earlier plan to replay
installed packages.

## Consequences

- Agents can install packages, and they persist with the container.
- An agent can change the system it runs in, and the change runs again in
  later sessions. Only `--strict` gives a verification that holds against a
  hostile agent.
- A failed launch stops a previously working kept container rather than
  deleting it. A newly created container that fails is removed (PR #111).
- See [](../security-model.md).
