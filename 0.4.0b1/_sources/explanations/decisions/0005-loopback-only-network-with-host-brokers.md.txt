# 5. Loopback-only network, with host brokers as the only way out

Date: 2026-12-14

## Status

Accepted

## Context

claude-sandbox first left egress open
([claude-sandbox ADR 5](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0005-network-egress-open.md)).
It later jailed it in a network namespace with a routing allowlist
([claude-sandbox ADR 15](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0015-network-egress-jail.md)),
and then added a socket-family filter for traffic that routing does not see
([claude-sandbox ADR 31](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0031-socket-filter.md)).
The threat it names is lateral movement into the site network, such as lab
devices with default passwords. That threat applies to t3-pod too.

## Decision

Give the container no network at all (`--network=none`). It has loopback
only, with no route, no DNS and no IPv6.

Every way out is a broker run by the launcher on the host. Each broker
listens on a Unix socket in a per-project folder under `XDG_RUNTIME_DIR`. That
folder is mounted read-only at `/egress`. In the container, `127.0.0.1:8181`,
`8182` and `8183` relay to the HTTPS, GitHub and GitLab brokers. The TCP relay
works differently ([ADR 16](0016-tcp-relay-with-explicit-grants.md)).

## Consequences

- There is no route table to get wrong. Each path out is a host process
  that applies its own policy, which the host can change live.
- Only clients that use a proxy or a broker work. Plain HTTP, SSH, UDP and
  DNS have no path unless a later decision adds one.
- Unlike claude-sandbox, t3-pod has no socket-family filter of its own. It
  relies on Podman's seccomp profile and on the empty network namespace.
- See [](../network-paths.md) and [](../security-model.md).
