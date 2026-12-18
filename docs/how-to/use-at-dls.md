# Use t3-pod at DLS

Notes for DLS staff using t3-pod on a DLS Linux workstation. They add to
[Start your first Claude session](../tutorials/try-it.md).

## Before you start

- **Check the policy.** The published
  [DLS policy](https://diamondlightsource.github.io/claude-sandbox/dls/claude-at-dls.html)
  requires claude-sandbox for Claude Code on DLS workstations. Confirm that
  t3-pod is approved for your work.
- **Use the latest t3-pod**, at least 0.2.1. Earlier versions have known
  problems on RHEL 8. See [Upgrade t3-pod](upgrade.md).
- **Use your DLS Claude account**, not a personal one.

## Install

```bash
module load uv
uv tool install t3-pod
t3-pod --version
```

If the command isn't found, run `uv tool update-shell` and reopen your
terminal.

The T3 window needs Chrome or Chromium: Firefox won't do. If
`command -v google-chrome chromium` prints nothing, install Chromium
[in your home folder](browser-home-install). It needs no `sudo`.

Then follow the tutorial from [Open T3 Code](first-launch).

## Reach DLS systems

The workspace can use public HTTPS sites. Private addresses are blocked until
you grant access from a host terminal, but an internal service with a public
address may already be reachable, so follow site policy. Grant only what the
work needs. Every process in the workspace can use a grant.

| To reach | Use |
| --- | --- |
| DLS GitLab | [A GitLab grant](self-managed-gitlab) with `--host` and `--internal` |
| Another workstation or a device | [A TCP grant](tcp-live-grants), such as `t3-pod tcp --grant HOST:22` |
| An IOC in the workspace, from Phoebus | [A forwarded Channel Access port](epics-ca-tcp) |
| Files outside the project | [An extra mount](mount-extra-paths.md) of the narrowest folder |

For the DLS GitLab, save a token with `read_api` and `read_repository`, then
grant it to a running session:

```bash
t3-pod glab-auth --host gitlab.diamond.ac.uk --add dls-gitlab-read
cd your_project_folder
t3-pod glab-auth --host gitlab.diamond.ac.uk --grant dls-gitlab-read --internal
```

If the grant says the address is public, run it again without `--internal`. In
the workspace, agents use it with
`glab --hostname gitlab.diamond.ac.uk --profile dls-gitlab-read`.

Run `t3-pod status` to see everything the workspace can reach.

Get the owner's approval before granting access to live equipment. t3-pod
doesn't pass in your host SSH keys or agent, so don't keep keys in the project
or in folders you mount.

## What has been tested

On one DLS RHEL 8 workstation with enforcing SELinux, these worked: the T3
window, Claude and Codex, GitHub, read-only DLS GitLab, and Phoebus with an
IOC in the workspace. The preview browser worked in the dedicated image. SSH to
another workstation reached the login stage, but nobody has tried a full login.

Telnet, PV Access, CA gateways and `--internal` against the DLS GitLab are
untested. See the
[acceptance results](acceptance.md) for details and
[Troubleshooting](troubleshooting.md) for known problems.
