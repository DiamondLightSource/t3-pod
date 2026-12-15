# Verify a running workspace

For offline host checks and site acceptance criteria, see
[](deployment.md).

Run `t3-pod verify --project PATH` on the host to run the full container
checks. Recreate sessions started before TCP control was available to use host
verification. Run `verify-sandbox` in the container, or use the installed skill. It
lists TCP grants without probing devices and checks the current session,
including the user and capabilities of its profile, mounts, lack of
direct routes, denied requests and a redirect to loopback. When PyPI is
excluded, its control checks for a denial instead of a successful download.
The agent shares the environment being measured. This is a diagnostic,
not an independent security audit.

Codex Auto applies its own workspace sandbox to shell commands. It can
block sockets before they reach the proxy. In that context the verifier
checks the inner sandbox and reports which outer tests were omitted.

Only a `--strict` verification is trustworthy against a malicious agent. In
the default profile the agent can change the container's system, which is
kept between launches. `t3-pod verify` runs the checker and its Python from
the workspace image's read-only mount at `/t3pod`, but the agent could still
influence it (for example through `/etc/ld.so.preload`), so there it checks
the configuration, not an adversary.
