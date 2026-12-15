---
name: verify-sandbox
description: Check the current dedicated Podman workspace boundaries using the image-installed battery. Run on request or when validating this workspace.
---

Run `/usr/local/bin/verify-sandbox` directly in this terminal. Never execute
a project copy. Report the exit status, count and any failed rows verbatim.
A missing check, command error or unreachable public control means the audit
is incomplete. Stop on failure. Do not repair the sandbox from inside it.

For a Codex sandbox run, report inner results separately. Run t3-pod verify
from the host for the container checks. T3 and the terminal share project
and thread state. The test covers only the observed session. Host policy,
broker outage and DNS tests need the separate host checks in the deployment
guide of the t3-pod documentation.
Do not print credentials or pairing tokens, or probe any real LAN services.
