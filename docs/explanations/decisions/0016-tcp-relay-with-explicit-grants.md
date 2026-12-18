# 16. A host TCP relay for explicitly granted private addresses

Date: 2026-12-15 (issue #4, PR #49; forwards in PR #73)

## Status

Accepted

## Context

DLS motion control and IOC testing need `ssh` and `telnet` to motion
controllers, and IOC asyn and StreamDevice connections, by real address or
name. None of these use an HTTP proxy, and the HTTPS broker refuses private
addresses ([ADR 9](0009-https-proxy-with-live-policy.md)). claude-sandbox
meets the same need with `allow-ip` routes in its egress jail
([claude-sandbox ADR 15](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0015-network-egress-jail.md))
and loopback port relays
([claude-sandbox ADR 20](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0020-local-port-all-agents.md)).

A first prototype relayed each endpoint over a Unix socket to a `socat` in
the pod (PR #23). It needed client configuration and an in-pod relay.

## Decision

- `--allow-ip` and `t3-pod tcp --grant` take a private IPv4 address, range
  or host name, with optional ports. They are kept apart from the HTTPS
  policy.
- From outside the container, through Podman's user namespace, the
  launcher adds the granted addresses to the pod's loopback with an nftables
  redirect to one listener. The host holds that listener in the pod's
  network namespace, so nothing in the pod can fake or widen it.
- For each connection the host reads the original destination, checks the
  current grants and connects from its own network identity. Names are
  resolved on the host into the pod's `/etc/hosts`.
- Grants to public, loopback and the host's own addresses are refused.
  A grant can be limited to ports. Revoking closes open connections that no
  remaining grant covers. At most 64 connections run at once.
- `t3-pod forward` exposes a pod service on a host loopback port, and
  reverse grants reach one exact port on the host's `127.0.0.1` (PR #73).

## Consequences

- Clients work unchanged, by real address or name.
- A grant gives every process in the pod arbitrary TCP to that address, or
  to its granted ports, as the host.
- UDP is not relayed, so EPICS name search needs explicit addresses.
- See [](../../how-to/tcp-relay.md).
