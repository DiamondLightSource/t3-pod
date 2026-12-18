# 9. A host HTTPS proxy: public hosts by default, private never, policy live

Date: 2026-12-14; live policy 2026-12-15 (PR #24)

## Status

Accepted

## Context

Agents need their provider APIs, package indexes and documentation. The
threat to guard against is reaching private hosts on the site network
([ADR 5](0005-loopback-only-network-with-host-brokers.md)). Users also need
to narrow or cut access while a session runs, without losing it.

## Decision

The HTTPS broker is a CONNECT proxy on the host.

- By default it allows any public IPv4 host on port 443.
- It resolves each name on the host, checks every answer and connects by
  number. It always refuses literal addresses, non-global and multicast
  answers, and addresses on non-default host routes. Ports 22 and 23 are
  never allowed, and plain HTTP is refused.
- `--allow` narrows the policy to names or wildcards. Another port needs an
  exact `host:port`.
- `t3-pod https` changes the policy of a running workspace from the host
  (PR #24). The policy lives on a control socket outside the container and
  the forge brokers share it. `--deny-all` is the emergency stop, and
  `--agents-only` keeps only the hosts the signed-in agents need (PR #70).

The default is open to public hosts, not closed, because private addresses
are refused whatever the policy, so the default already blocks the lateral
movement that matters most.

## Consequences

- CONNECT limits destinations, not content. A tunnel to an allowed host can
  carry anything. Shared hosting and public relays need site policy.
- Loopback is in `NO_PROXY` so local servers such as T3's MCP server work
  (PR #44).
- Private devices need the separate TCP relay
  ([ADR 16](0016-tcp-relay-with-explicit-grants.md)).
- See [](../../how-to/https-policy.md).
