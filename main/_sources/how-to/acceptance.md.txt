# Compare release acceptance results

## Run on the host

Use a disposable, unprivileged account without credentials on an x86-64
Linux host outside any sandbox. Install local rootless Podman, Git, uv,
nsenter, ip and nft. Check that `podman unshare true` works. Run from
the root of a trusted checkout on a writable, executable filesystem.
Building the workspace image needs registry, package and tool downloads.
The tests also need GHCR for the devcontainer, npm for the pinned
devcontainer CLI and PyPI for the verifier.

```bash
uv run --locked t3-pod build
podman pull ghcr.io/diamondlightsource/ubuntu-devcontainer:resolute
mkdir -p build/acceptance
T3_POD_TEST_HOST=1 uv run --locked python -m pytest -o addopts='' -v tests/host_acceptance.py \
  --junitxml="build/acceptance/$(git describe --always --dirty --tags).xml"
```

This file is opt-in. Normal pytest runs do not start the host suite.
It uses temporary projects, launcher state and synthetic provider files.
It makes no GitHub grants or paid model calls. It starts T3 via the foreground
launcher and uses control sockets and attached commands. It removes its
test workspaces and thread volumes on normal teardown. Image layers,
download caches and build tags can remain. No desktop is required.

The default host run covers 12 cases. Export either variable below before
running pytest to include the extra checks in the same report.

- `T3_POD_TEST_APT=1` installs cowsay inside a disposable devcontainer and
  checks that it survives a restart.
- `T3_POD_TEST_LAN=1` runs the [TCP smoke test](run-tests.md) in both
  devcontainer profiles. Use a trusted, isolated test network. It opens
  temporary unauthenticated listeners on the workstation's LAN address and
  substitutes that address for a device in the test process. The devcontainer
  must have ssh, telnet and nc. This checks client connectivity to fixtures,
  not authentication or routing to a real DLS device.

Review failure output for sensitive details before sharing reports.
Archive each XML report with the release's test artifacts. The suite records
the launcher version, checkout commit, image ID and Podman version. Compare
cases by name and profile on the same host. Investigate a previous pass
becoming a failure. Mark a missing or skipped case as unverified. Add a
dated section below for each release, including any manual results. Keep
raw logs, tokens, sign-in links and account names out of this page.

## 0.1.1 — 17 December 2026

First automated host run, for tag `0.1.1` (`9a9896e`) with the published
workspace image, Podman 4.9.4 on RHEL 8. All 12 default cases passed.
The b8 desktop and live account checks below were not repeated.

| Repeatable check | Result | Notes |
| --- | --- | --- |
| 12 default cases | Pass | Includes `test_verify` in all four profiles. |
| `test_apt` | Pass | Passed on a rerun by itself. The first attempt timed out after 300 seconds, cause not established. |
| `test_lan` | Unverified | Skipped in both profiles. Needs an isolated test network. |

### EPICS with host Phoebus

| Check | Result | Evidence or remaining gap |
| --- | --- | --- |
| Channel Access over `t3-pod forward` | Pass | Phoebus in the ec-phoebus container on the host read and wrote PVs from a soft IOC in a dedicated workspace, following the [TCP steps](#epics-ca-tcp). Revoking the forward disconnected both PVs. The IOC kept running. |
| PV Access, CA gateway, multiple IOCs | Unverified | See [issue 33](https://github.com/DiamondLightSource/t3-pod/issues/33). |

### RHEL 8 with enforcing SELinux

| Check | Result | Evidence or remaining gap |
| --- | --- | --- |
| `tests.deployment --require-selinux` | Pass | SELinux enabled in Podman and enforcing. File ownership, isolated network, proxy loss and the confined headless browser passed, with the project on local scratch storage. |
| GitHub profiles in the host keyring | Fail | `gh-auth --saved`, `gh-auth --add readonly` and the automatic `readonly` grant fail with the libsecret 0.18 in RHEL 8. `--grant` works. Fixed after 0.1.1 by [PR 92](https://github.com/DiamondLightSource/t3-pod/pull/92). |
| SELinux audit denials | Unverified | Review the denials logged during the run, as the [DLS guide](dls.md) asks. |
| Site GitLab | Pass | `tests/gitlab_smoke.py` refused reads before the grant, passed all its checks during it, including refusing an ungranted profile, and refused reads again after removal. Unlike the [DLS guide](dls.md), this used a personal read-only token, the everyday host account and an existing project. |

## 0.1.0b8 — 16 December 2026

Manual desktop baseline for tag `0.1.0b8` (`93f3dba`), with T3 0.1.16.
These were interactive checks on one workstation before the automated
suite existed. The test names identify the closest repeatable checks.
A pass here does not establish coverage on another OS or architecture.

| Repeatable check | Result | Observed on b8 |
| --- | --- | --- |
| `test_verify` | Pass | Dedicated and devcontainer workspaces in default and strict modes. Strict devcontainer ran as uid 1000 and could edit the project. |
| `test_build_approval` | Pass | Changed Dockerfile or untracked context file blocked unattended launch. Ordinary source edits outside the context did not. Dockerfile change recreated the kept container. |
| `test_siblings` | Pass | Sibling readable, write refused, explicit writable parent allowed the edit, removing it restored protection. |
| `test_stop` | Pass | Duplicate launch refused, shell attached, explicit stop ended window and shell. Relaunch reused the container. |
| `test_reset` | Pass | Rebuild removed installed software. T3 retained terminal history. |
| `test_apt` | Pass | Installed cowsay in default devcontainer and used it after relaunch. |
| `test_forward` | Pass | Host reached a service in the pod and access stopped after withdrawal. |
| `test_reverse` | Pass | Refused before grant, HTTP 200 during grant, open connection ended and new connection refused after revoke. Host service still answered locally. |
| `test_policy_isolation` | Pass | Agents-only allowed fresh agent replies. Denying HTTPS in one workspace left another working. Reset restored access. |
| `test_provider_profiles` | Pass | Named profiles persisted independently. Deliberate sharing reused CLI logins with separate project files and history. The automated test uses synthetic profiles. |
| `test_lan` | Unverified | SSH connected but closed before a server banner arrived. Telnet was not tested. Loopback forwarding exercises a different path. |

### Desktop and live accounts

| Check | Result | Evidence or remaining gap |
| --- | --- | --- |
| Desktop lifetime | Pass | Closing the window kept an attached host shell alive. Exiting the last shell ended the session. |
| External links | Pass | PR and issue panels, host handoff, terminal and sign-in links, Linked Items right-click. |
| Claude and Codex login | Partial | Individual sign-ins worked. Cancelling one Claude attempt left the other usable. With overlapping Codex attempts the first failed and the second succeeded. Cause unknown. |
| GitHub | Partial | Native issue and PR reads worked. Withdrawal blocked new shim token lookups. Native reads continued until a restart without grants. Live re-grant worked. Settings still reported GitHub unavailable. |
| Embedded preview | Unverified | [Issue 66](https://github.com/DiamondLightSource/t3-pod/issues/66) remains open. The external browser is separate. Fixed after 0.1.2 for the prebuilt image, not for devcontainers. |
| DLS deployment | Unverified | Real private LAN SSH and Telnet, GitLab, EPICS and RHEL with enforcing SELinux still need site evidence. |

Keep [issue 51](https://github.com/DiamondLightSource/t3-pod/issues/51) open for the outstanding site checks.

### Changes to check after b8

- [PR 79](https://github.com/DiamondLightSource/t3-pod/pull/79) added
  GitHub discovery probes. Check Settings in a rebuilt image with and
  without an explicitly shared grant.
- [PR 80](https://github.com/DiamondLightSource/t3-pod/pull/80) changed
  startup output. Check unchanged launches, changed access, a refused
  Dockerfile change and prompts following verbose build logs.
