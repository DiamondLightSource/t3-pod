# Verify a running workspace

Run `t3-pod verify --project PATH` on the host to run the full container
checks and list TCP grants without probing devices. To see what a project can
reach, run [`t3-pod status`](project-status) instead. In either workspace,
run `verify-sandbox` in the container or use the Claude or Codex skill.
Devcontainers use the verifier at `/t3pod/usr/local/bin/verify-sandbox`,
the configured workspace folder and the launched user’s home. The launcher
checks PID isolation because the project chooses its own entrypoint.

The verifier checks the current session,
including the user and capabilities of its profile, mounts, lack of
direct routes, denied requests and a redirect to loopback. When PyPI is
excluded, its control checks for a denial instead of a successful download.
The agent shares the environment being measured. This is a diagnostic,
not an independent security audit.

Codex Auto applies its own workspace sandbox to shell commands. It can
block sockets before they reach the proxy. In that context the verifier
checks the inner sandbox and reports `INCOMPLETE` even if all inner checks
pass. Exit status zero then covers only those inner checks. Use the host
command for the omitted checks and current HTTPS policy.
If launch settings are missing, restart with a matching launcher and image.

Only a `--strict` verification is trustworthy against a malicious agent. In
the default profile the agent can change the container's system, which is
kept between launches. `t3-pod verify` runs the checker and its Python from
the workspace image's read-only mount at `/t3pod`, but the agent could still
influence it (for example through `/etc/ld.so.preload`), so there it checks
the configuration, not an adversary.
