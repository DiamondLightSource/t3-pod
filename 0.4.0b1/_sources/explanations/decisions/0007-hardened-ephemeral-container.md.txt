# 7. A non-root, read-only container removed at exit

Date: 2026-12-14

## Status

Superseded by [ADR 15](0015-two-runtime-profiles-and-kept-container.md)

## Context

The first version aimed for the smallest possible footprint inside the
container. Agents should not be able to change the system they run in, and
nothing should survive from one session to the next except the project and
T3's state.

## Decision

Run T3 and the agents as a mapped non-root user (commit f8e0054) with a
read-only root filesystem, no capabilities and a temporary home. Remove the
container when the session ends.

Two workarounds followed for missing packages:

- Host-installed live tools (`--live-tools`, PR #22): the host fetched
  selected Ubuntu packages and placed them in an opt-in session.
- Offline developer stages (PR #27): reviewed project images built offline
  on a trusted local base.

## Consequences

- Agents could not `apt install` anything, which blocked ordinary work.
- Live tools supported only packages without maintainer scripts or
  dependencies.
- The offline stage could not run real project devcontainers such as ibek's.
- On 2026-12-15 both workarounds were removed, and this decision was
  replaced by the two profiles of ADR 15. This profile survives as
  `--strict`.
