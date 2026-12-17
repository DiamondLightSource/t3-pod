# Use t3-pod at DLS

Notes for DLS staff using t3-pod on a DLS Linux workstation. They add to
[Start your first Claude session](../tutorials/try-it.md).

## Before you start

- **Check the policy.** The published
  [DLS policy](https://diamondlightsource.github.io/claude-sandbox/dls/claude-at-dls.html)
  requires claude-sandbox for Claude Code on DLS workstations. Confirm that
  t3-pod is approved for your work.
- **Use t3-pod 0.1.2 or later.** Earlier versions can't list saved GitHub
  profiles on RHEL 8.
- **Use your DLS Claude account**, not a personal one.

## Install

```bash
module load uv
uv tool install t3-pod
t3-pod --version
```

Then follow the tutorial from [Open T3 Code](../tutorials/try-it.md).

## Reach DLS systems

The workspace can use public HTTPS sites but no internal machine until you
grant access from a host terminal. Grant only what the work needs. Every
process in the workspace can use a grant.

| To reach | Use |
| --- | --- |
| DLS GitLab | [A GitLab grant](self-managed-gitlab) with `--host` and `--internal-ip` |
| Another workstation or a device | [A TCP grant](tcp-live-grants), such as `t3-pod tcp --grant HOST:22` |
| An IOC in the workspace, from Phoebus | [A forwarded Channel Access port](epics-ca-tcp) |
| Files outside the project | [An extra mount](mount-extra-paths.md) of the narrowest folder |

Get the owner's approval before granting access to live equipment. Your host
SSH keys and agent aren't available in the workspace.

## What has been tested

On one DLS RHEL 8 workstation with enforcing SELinux, these worked: the T3
window, Claude and Codex, GitHub, read-only DLS GitLab, and Phoebus with an
IOC in the workspace. SSH to another workstation reached the login stage,
but nobody has tried a full login.

Telnet, PV Access and CA gateways are untested. See the
[acceptance results](acceptance.md) for details and
[Troubleshooting](troubleshooting.md) for known problems.
