# 4. One rootless Podman container per project folder

Date: 2026-12-14

## Status

Accepted

## Context

claude-sandbox runs inside the user's VS Code devcontainer. That container
is shared with the editor, its extensions and the user's own credentials,
so claude-sandbox adds a bubblewrap jail inside it around each agent process
([claude-sandbox ADR 4](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0004-bwrap-isolation.md)).

t3-pod avoids the shared container instead. It launches its own container,
or its own instance of the project's devcontainer, separate from any VS Code
one, so nothing else lives inside it. The extra jail is then unnecessary. It
would also fit T3 badly: T3 is a long-running server that starts the agents
itself, so wrapping each agent process would not cover the server.

claude-sandbox also decided never to run its jail natively on the host
([claude-sandbox ADR 30](https://github.com/DiamondLightSource/claude-sandbox/blob/main/docs/explanations/decisions/0030-no-native-host-mode.md)).

## Decision

The container is the sandbox. The launcher runs on the host and starts one
rootless Podman container per project folder, holding T3, the agents and the
project. There is no inner jail and no native host mode. A project's
devcontainer gets its own instance, never the one VS Code uses
([ADR 14](0014-launch-project-devcontainers.md)).

- The project path selects the container, the T3 state volume and the
  browser profile. Moving a project changes its identity.
- The launcher creates the container, inspects it and starts it only if
  the configuration and mounts match exactly what it expects. It repeats the
  check before every restart. Anything else is refused.
- Rootless Podman means an escape lands as the user's own unprivileged
  account.

## Consequences

- Podman is a host requirement, and the host must allow rootless
  containers.
- T3 and the agents share the same access. Grants, mounts and provider files
  are visible to all of them. The preview browser is the exception: it runs
  as uid 1000 with no capabilities and cannot enter `/root`.
- The strict inspection is what lets later features, such as kept
  containers and devcontainers, reuse a container safely
  ([ADR 14](0014-launch-project-devcontainers.md),
  [ADR 15](0015-two-runtime-profiles-and-kept-container.md)).
- See [](../architecture.md).
